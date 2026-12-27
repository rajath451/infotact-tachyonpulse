//! High-speed folded-stack parser and HashMap sample counter in Rust (NFR-04).

use std::collections::HashMap;
use std::fmt;
use std::time::{SystemTime, UNIX_EPOCH};

/// Return the current UTC timestamp formatted as ISO 8601 (`YYYY-MM-DDTHH:MM:SS.ffffffZ`).
pub fn utc_now_iso() -> String {
    let dur = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let total_secs = dur.as_secs();
    let micros = dur.subsec_micros();

    let days = (total_secs / 86_400) as i64;
    let rem = total_secs % 86_400;
    let hour = rem / 3_600;
    let minute = (rem % 3_600) / 60;
    let second = rem % 60;

    // Howard Hinnant civil-from-days conversion for proleptic Gregorian UTC date.
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = y + if month <= 2 { 1 } else { 0 };

    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}.{micros:06}Z")
}

/// Error returned when parsing malformed folded-stack input or invalid parameters.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParseError {
    pub message: String,
}

impl ParseError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.message)
    }
}

impl std::error::Error for ParseError {}

/// Parsed representation of one folded stack line (`<frames> <count>`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FoldedRecord {
    pub frames: Vec<String>,
    pub sample_count: u64,
    pub thread_id: Option<u64>,
}

/// Aggregated stack entry matching `docs/schema.json` (`stackAggregate` fields).
#[derive(Debug, Clone, PartialEq)]
pub struct StackAggregate {
    pub stack: String,
    pub sample_count: u64,
    pub percentage: f64,
}

/// Round floating-point values consistently to two decimal places.
pub fn round_two_decimals(value: f64) -> f64 {
    (value * 100.0).round() / 100.0
}

fn parse_folded_line_with_min(
    raw: &str,
    min_count: u64,
) -> Result<Option<FoldedRecord>, ParseError> {
    let text = raw.trim();
    if text.is_empty() || text.starts_with('#') {
        return Ok(None);
    }

    let (stack_part, count_part) = text
        .rsplit_once(char::is_whitespace)
        .ok_or_else(|| {
            ParseError::new(format!(
                "Invalid folded stack line (expected '<stack> <count>'): {raw:?}"
            ))
        })?;

    let stack_trimmed = stack_part.trim();
    let count_trimmed = count_part.trim();
    if stack_trimmed.is_empty() || count_trimmed.is_empty() {
        return Err(ParseError::new(format!("Invalid folded stack line: {raw:?}")));
    }

    let sample_count: u64 = count_trimmed
        .parse()
        .map_err(|_| ParseError::new(format!("Invalid sample count in folded line {raw:?}")))?;
    if sample_count < min_count {
        return Err(ParseError::new(format!("sample_count must be >= {min_count}")));
    }

    let mut frames: Vec<String> = stack_trimmed
        .split(';')
        .map(str::trim)
        .filter(|part| !part.is_empty())
        .map(ToOwned::to_owned)
        .collect();

    if frames.is_empty() {
        return Err(ParseError::new(format!(
            "No stack frames found in folded line {raw:?}"
        )));
    }

    let mut thread_id: Option<u64> = None;
    if frames.len() > 1 {
        if let Some(tid_str) = frames[0].strip_prefix("tid:") {
            if !tid_str.is_empty() && tid_str.chars().all(|c| c.is_ascii_digit()) {
                if let Ok(tid) = tid_str.parse::<u64>() {
                    thread_id = Some(tid);
                    frames.remove(0);
                }
            }
        }
    }

    Ok(Some(FoldedRecord {
        frames,
        sample_count,
        thread_id,
    }))
}

/// Parse a single folded-stack line (`[tid:<id>;]frame1;frame2 <count>`).
/// Returns `Ok(None)` for empty lines and `#` comment lines.
pub fn parse_folded_line(raw: &str) -> Result<Option<FoldedRecord>, ParseError> {
    parse_folded_line_with_min(raw, 1)
}

/// Parse a folded-stack line while allowing zero baseline sample counts (`0`).
pub fn parse_folded_line_allow_zero(raw: &str) -> Result<Option<FoldedRecord>, ParseError> {
    parse_folded_line_with_min(raw, 0)
}

fn append_folded_lines(
    input: &str,
    min_count: u64,
    out: &mut Vec<FoldedRecord>,
) -> Result<(), ParseError> {
    for line in input.lines() {
        if let Some(record) = parse_folded_line_with_min(line, min_count)? {
            out.push(record);
        }
    }
    Ok(())
}

/// Parse multi-line folded-stack input into structured records.
pub fn parse_folded_lines(input: &str) -> Result<Vec<FoldedRecord>, ParseError> {
    let mut records = Vec::new();
    append_folded_lines(input, 1, &mut records)?;
    Ok(records)
}

/// Parse a batch of folded-stack entries directly from Python arrays (each entry may contain >=1 line).
pub fn parse_folded_batch(batches: &[String]) -> Result<Vec<FoldedRecord>, ParseError> {
    let mut records = Vec::with_capacity(batches.len());
    for entry in batches {
        append_folded_lines(entry, 1, &mut records)?;
    }
    Ok(records)
}

/// Parse a batch of folded-stack entries while allowing zero baseline counts (`0`).
pub fn parse_folded_batch_allow_zero(batches: &[String]) -> Result<Vec<FoldedRecord>, ParseError> {
    let mut records = Vec::with_capacity(batches.len());
    for entry in batches {
        append_folded_lines(entry, 0, &mut records)?;
    }
    Ok(records)
}

/// High-speed HashMap counter merging duplicate stack paths across sample batches.
#[derive(Debug, Default, Clone)]
pub struct StackCounter {
    counts: HashMap<String, u64>,
    total_samples: u64,
}

impl StackCounter {
    pub fn new() -> Self {
        Self::default()
    }

    /// Add pre-split frames (including single-frame stacks) into the HashMap cleanly.
    pub fn add_frames(&mut self, frames: &[String], sample_count: u64) -> Result<(), ParseError> {
        let cleaned: Vec<String> = frames.iter().map(|f| f.trim().to_owned()).collect();
        if cleaned.is_empty() || cleaned.iter().any(String::is_empty) {
            return Err(ParseError::new(
                "frames must be a non-empty list of non-empty strings",
            ));
        }
        if sample_count < 1 {
            return Err(ParseError::new("sample_count must be >= 1"));
        }

        let key = cleaned.join(";");
        let entry = self.counts.entry(key).or_insert(0);
        *entry = entry.saturating_add(sample_count);
        self.total_samples = self.total_samples.saturating_add(sample_count);
        Ok(())
    }

    fn merge_records(&mut self, records: Vec<FoldedRecord>) -> usize {
        let count = records.len();
        for record in records {
            let key = record.frames.join(";");
            let entry = self.counts.entry(key).or_insert(0);
            *entry = entry.saturating_add(record.sample_count);
            self.total_samples = self.total_samples.saturating_add(record.sample_count);
        }
        count
    }

    /// Parse and merge multi-line folded-stack text into the counter atomically.
    pub fn add_folded_lines(&mut self, input: &str) -> Result<usize, ParseError> {
        let parsed = parse_folded_lines(input)?;
        Ok(self.merge_records(parsed))
    }

    /// Parse and merge a batch slice of folded-stack entries into the counter atomically.
    pub fn add_folded_batch(&mut self, batches: &[String]) -> Result<usize, ParseError> {
        let parsed = parse_folded_batch(batches)?;
        Ok(self.merge_records(parsed))
    }

    /// Parse and merge folded-stack batches while allowing zero baseline counts (`0`).
    pub fn add_folded_batch_allow_zero(&mut self, batches: &[String]) -> Result<usize, ParseError> {
        let parsed = parse_folded_batch_allow_zero(batches)?;
        Ok(self.merge_records(parsed))
    }

    pub fn total_samples(&self) -> u64 {
        self.total_samples
    }

    pub fn unique_stacks(&self) -> usize {
        self.counts.len()
    }

    pub fn clear(&mut self) {
        self.counts.clear();
        self.total_samples = 0;
    }

    /// Compute aggregated counts and rounded percentages sorted by descending sample count.
    pub fn summarize(&self) -> Vec<StackAggregate> {
        if self.counts.is_empty() {
            return Vec::new();
        }

        let total = self.total_samples as f64;
        let mut results: Vec<StackAggregate> = self
            .counts
            .iter()
            .map(|(stack, &count)| {
                let pct = if self.total_samples == 0 {
                    0.0
                } else {
                    let raw_pct = ((count as f64) / total) * 100.0;
                    round_two_decimals(raw_pct.clamp(0.0, 100.0))
                };
                StackAggregate {
                    stack: stack.clone(),
                    sample_count: count,
                    percentage: pct,
                }
            })
            .collect();

        results.sort_by(|a, b| {
            b.sample_count
                .cmp(&a.sample_count)
                .then_with(|| a.stack.cmp(&b.stack))
        });
        results
    }
}

/// Convenience helper parsing and aggregating raw folded-stack lines in one pass.
pub fn aggregate_folded_lines(input: &str) -> Result<Vec<StackAggregate>, ParseError> {
    let mut counter = StackCounter::new();
    counter.add_folded_lines(input)?;
    Ok(counter.summarize())
}

/// Convenience helper parsing and aggregating batched folded-stack arrays in one pass.
pub fn aggregate_folded_batch(batches: &[String]) -> Result<Vec<StackAggregate>, ParseError> {
    let mut counter = StackCounter::new();
    counter.add_folded_batch(batches)?;
    Ok(counter.summarize())
}

/// Convenience helper aggregating batches while preserving zero-count baseline entries (`0.0%`).
pub fn aggregate_folded_batch_allow_zero(
    batches: &[String],
) -> Result<Vec<StackAggregate>, ParseError> {
    let mut counter = StackCounter::new();
    counter.add_folded_batch_allow_zero(batches)?;
    Ok(counter.summarize())
}