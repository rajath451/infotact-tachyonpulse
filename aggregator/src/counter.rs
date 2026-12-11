//! High-speed folded-stack parser, HashMap aggregator, and blocker helper for TachyonPulse.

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

/// Blocker evaluation result for synchronous stalls inside async coroutines.
#[derive(Debug, Clone, PartialEq)]
pub struct BlockerEvaluation {
    pub coroutine: String,
    pub duration_ms: f64,
    pub threshold_ms: f64,
    pub severity: String,
    pub message: String,
}

/// Regression diff entry comparing baseline (Commit A) vs target (Commit B).
#[derive(Debug, Clone, PartialEq)]
pub struct StackDiff {
    pub stack: String,
    pub baseline_pct: f64,
    pub target_pct: f64,
    pub delta_pct: f64,
    pub status: String,
}

fn round_two_decimals(value: f64) -> f64 {
    (value * 100.0).round() / 100.0
}

/// Parse a single folded-stack line (`[tid:<id>;]frame1;frame2 <count>`).
/// Returns `Ok(None)` for empty lines and `#` comment lines.
pub fn parse_folded_line(raw: &str) -> Result<Option<FoldedRecord>, ParseError> {
    let text = raw.trim();
    if text.is_empty() || text.starts_with('#') {
        return Ok(None);
    }

    let (stack_part, count_part) = text
        .rsplit_once(char::is_whitespace)
        .ok_or_else(|| ParseError::new(format!("Invalid folded stack line (expected '<stack> <count>'): {raw:?}")))?;

    let stack_trimmed = stack_part.trim();
    let count_trimmed = count_part.trim();
    if stack_trimmed.is_empty() || count_trimmed.is_empty() {
        return Err(ParseError::new(format!("Invalid folded stack line: {raw:?}")));
    }

    let sample_count: u64 = count_trimmed
        .parse()
        .map_err(|_| ParseError::new(format!("Invalid sample count in folded line {raw:?}")))?;
    if sample_count < 1 {
        return Err(ParseError::new("sample_count must be >= 1"));
    }

    let mut frames: Vec<String> = stack_trimmed
        .split(';')
        .map(str::trim)
        .filter(|part| !part.is_empty())
        .map(ToOwned::to_owned)
        .collect();

    if frames.is_empty() {
        return Err(ParseError::new(format!("No stack frames found in folded line {raw:?}")));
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

/// Parse multi-line folded-stack input into structured records.
pub fn parse_folded_lines(input: &str) -> Result<Vec<FoldedRecord>, ParseError> {
    let mut records = Vec::new();
    for line in input.lines() {
        if let Some(record) = parse_folded_line(line)? {
            records.push(record);
        }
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

    /// Add pre-split frames and sample count into the HashMap.
    pub fn add_frames(&mut self, frames: &[String], sample_count: u64) -> Result<(), ParseError> {
        if frames.is_empty() || frames.iter().any(|f| f.trim().is_empty()) {
            return Err(ParseError::new("frames must be a non-empty list of non-empty strings"));
        }
        if sample_count < 1 {
            return Err(ParseError::new("sample_count must be >= 1"));
        }

        let key = frames.join(";");
        *self.counts.entry(key).or_insert(0) += sample_count;
        self.total_samples += sample_count;
        Ok(())
    }

    /// Parse and merge multi-line folded-stack text into the counter.
    /// Note: validates all lines before mutating internal state on error? Uses temporary parse pass.
    pub fn add_folded_lines(&mut self, input: &str) -> Result<usize, ParseError> {
        let parsed = parse_folded_lines(input)?;
        let count = parsed.len();
        for record in parsed {
            let key = record.frames.join(";");
            *self.counts.entry(key).or_insert(0) += record.sample_count;
            self.total_samples += record.sample_count;
        }
        Ok(count)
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
        if self.total_samples == 0 || self.counts.is_empty() {
            return Vec::new();
        }

        let total = self.total_samples as f64;
        let mut results: Vec<StackAggregate> = self
            .counts
            .iter()
            .map(|(stack, &count)| {
                let raw_pct = ((count as f64) / total) * 100.0;
                let pct = round_two_decimals(raw_pct.clamp(0.0, 100.0));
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

/// Evaluate whether a coroutine execution slice breached `threshold_ms`.
pub fn check_blocker(
    coroutine: &str,
    duration_ms: f64,
    threshold_ms: f64,
    critical_ms: f64,
) -> Result<Option<BlockerEvaluation>, ParseError> {
    if coroutine.trim().is_empty() {
        return Err(ParseError::new("coroutine must be a non-empty string"));
    }
    if !duration_ms.is_finite() || duration_ms <= 0.0 {
        return Err(ParseError::new("duration_ms must be > 0"));
    }
    if !threshold_ms.is_finite() || threshold_ms <= 0.0 {
        return Err(ParseError::new("threshold_ms must be > 0"));
    }
    if !critical_ms.is_finite() || critical_ms < threshold_ms {
        return Err(ParseError::new("critical_ms must be >= threshold_ms"));
    }

    if duration_ms <= threshold_ms {
        return Ok(None);
    }

    let rounded_ms = (duration_ms * 1000.0).round() / 1000.0;
    let severity = if rounded_ms >= critical_ms {
        "critical"
    } else {
        "warning"
    };
    let message = format!(
        "Event loop blocked for {rounded_ms:.2}ms (threshold {threshold_ms:.2}ms) in {coroutine}"
    );

    Ok(Some(BlockerEvaluation {
        coroutine: coroutine.to_owned(),
        duration_ms: rounded_ms,
        threshold_ms,
        severity: severity.to_owned(),
        message,
    }))
}

/// Compare baseline vs target aggregated percentages for Commit A vs B regressions.
pub fn diff_aggregates(baseline: &[StackAggregate], target: &[StackAggregate]) -> Vec<StackDiff> {
    let base_map: HashMap<&str, f64> = baseline
        .iter()
        .map(|item| (item.stack.as_str(), item.percentage))
        .collect();
    let target_map: HashMap<&str, f64> = target
        .iter()
        .map(|item| (item.stack.as_str(), item.percentage))
        .collect();

    let mut all_stacks: Vec<&str> = base_map.keys().copied().collect();
    for &key in target_map.keys() {
        if !base_map.contains_key(key) {
            all_stacks.push(key);
        }
    }

    let mut diffs: Vec<StackDiff> = all_stacks
        .into_iter()
        .map(|stack| {
            let b_pct = round_two_decimals(*base_map.get(stack).unwrap_or(&0.0));
            let t_pct = round_two_decimals(*target_map.get(stack).unwrap_or(&0.0));
            let delta = round_two_decimals(t_pct - b_pct);
            let status = if delta > 0.0 {
                "regression"
            } else if delta < 0.0 {
                "improvement"
            } else {
                "unchanged"
            };
            StackDiff {
                stack: stack.to_owned(),
                baseline_pct: b_pct,
                target_pct: t_pct,
                delta_pct: delta,
                status: status.to_owned(),
            }
        })
        .collect();

    diffs.sort_by(|a, b| {
        b.delta_pct
            .abs()
            .total_cmp(&a.delta_pct.abs())
            .then_with(|| a.stack.cmp(&b.stack))
    });
    diffs
}
