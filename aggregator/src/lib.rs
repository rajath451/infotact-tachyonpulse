//! Native Rust/PyO3 folded-stack aggregator and differential flamegraph crate.

pub mod bindings;
pub mod counter;
pub mod diff_engine;
pub mod parser;

use pyo3::prelude::*;

pub use diff_engine::{
    check_blocker, diff_aggregates, diff_folded_strings, diff_folded_trees, format_delta_pct,
    BlockerEvaluation, StackDiff, TreeDiffSummary,
};
pub use parser::{
    aggregate_folded_batch, aggregate_folded_batch_allow_zero, aggregate_folded_lines,
    parse_folded_batch, parse_folded_batch_allow_zero, parse_folded_line,
    parse_folded_line_allow_zero, parse_folded_lines, round_two_decimals, utc_now_iso,
    FoldedRecord, ParseError, StackAggregate, StackCounter,
};

const DEFAULT_MAX_CAPTURED_ERRORS: usize = 8;

/// Fault-tolerant aggregation summary returning valid aggregates plus skipped partial-line counts.
#[derive(Debug, Clone, PartialEq)]
pub struct PartialAggregationReport {
    pub aggregates: Vec<StackAggregate>,
    pub accepted_lines: usize,
    pub skipped_lines: usize,
    pub sample_errors: Vec<String>,
}

fn ingest_tolerant_lines(
    input: &str,
    counter: &mut StackCounter,
    accepted_lines: &mut usize,
    skipped_lines: &mut usize,
    sample_errors: &mut Vec<String>,
    max_errors: usize,
) {
    // Stream lines directly into StackCounter without allocating an intermediate Vec<FoldedRecord>.
    for raw_line in input.lines() {
        match parse_folded_line(raw_line) {
            Ok(None) => {}
            Ok(Some(record)) => {
                if counter.add_frames(&record.frames, record.sample_count).is_ok() {
                    *accepted_lines += 1;
                } else {
                    *skipped_lines += 1;
                }
            }
            Err(err) => {
                *skipped_lines += 1;
                if sample_errors.len() < max_errors {
                    sample_errors.push(err.message);
                }
            }
        }
    }
}

/// Stream-aggregate folded lines while recovering gracefully from partial/corrupted lines (NFR-03).
pub fn aggregate_folded_lines_tolerant(input: &str) -> PartialAggregationReport {
    let mut counter = StackCounter::new();
    let mut accepted_lines = 0usize;
    let mut skipped_lines = 0usize;
    let mut sample_errors = Vec::new();

    ingest_tolerant_lines(
        input,
        &mut counter,
        &mut accepted_lines,
        &mut skipped_lines,
        &mut sample_errors,
        DEFAULT_MAX_CAPTURED_ERRORS,
    );

    PartialAggregationReport {
        aggregates: counter.summarize(),
        accepted_lines,
        skipped_lines,
        sample_errors,
    }
}

/// Stream-aggregate folded batches while skipping partial/malformed entries cleanly (NFR-03).
pub fn aggregate_folded_batch_tolerant(batches: &[String]) -> PartialAggregationReport {
    let mut counter = StackCounter::new();
    let mut accepted_lines = 0usize;
    let mut skipped_lines = 0usize;
    let mut sample_errors = Vec::new();

    for entry in batches {
        ingest_tolerant_lines(
            entry,
            &mut counter,
            &mut accepted_lines,
            &mut skipped_lines,
            &mut sample_errors,
            DEFAULT_MAX_CAPTURED_ERRORS,
        );
    }

    PartialAggregationReport {
        aggregates: counter.summarize(),
        accepted_lines,
        skipped_lines,
        sample_errors,
    }
}

#[pymodule]
fn tachyonpulse_aggregator(m: &Bound<'_, PyModule>) -> PyResult<()> {
    bindings::register_module(m)
}

#[cfg(test)]
mod tests {
    use super::{
        aggregate_folded_batch_tolerant, aggregate_folded_lines_tolerant,
        DEFAULT_MAX_CAPTURED_ERRORS,
    };

    #[test]
    fn test_partial_read_recovery_and_bounded_error_capture() {
        let mut lines = String::from("main;api;db 6\ncorrupted_partial_line\nmain;health 4\n");
        for idx in 0..20 {
            lines.push_str(&format!("bad_line_{idx}\n"));
        }

        let report = aggregate_folded_lines_tolerant(&lines);
        println!(
            "Tolerant lines -> accepted={}, skipped={}, capped_errors={}, top_stack={} ({}%)",
            report.accepted_lines,
            report.skipped_lines,
            report.sample_errors.len(),
            report.aggregates[0].stack,
            report.aggregates[0].percentage
        );

        assert_eq!(report.accepted_lines, 2);
        assert_eq!(report.skipped_lines, 21);
        assert_eq!(report.sample_errors.len(), DEFAULT_MAX_CAPTURED_ERRORS);
        assert_eq!(report.aggregates.len(), 2);
        assert_eq!(report.aggregates[0].stack, "main;api;db");
        assert!((report.aggregates[0].percentage - 60.0).abs() < 1e-6);

        let batch = vec![
            "worker;task_a 3\nbroken_entry".to_string(),
            "worker;task_b 7".to_string(),
        ];
        let batch_report = aggregate_folded_batch_tolerant(&batch);
        assert_eq!(batch_report.accepted_lines, 2);
        assert_eq!(batch_report.skipped_lines, 1);
        assert_eq!(batch_report.aggregates[0].stack, "worker;task_b");
        assert!((batch_report.aggregates[0].percentage - 70.0).abs() < 1e-6);
    }
}