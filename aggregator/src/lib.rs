//! Native Rust/PyO3 folded-stack aggregator and differential flamegraph crate.

pub mod bindings;
pub mod counter;
pub mod diff_engine;
pub mod parser;

use pyo3::prelude::*;

pub use diff_engine::{
    check_blocker, diff_aggregates, diff_folded_strings, diff_folded_trees, BlockerEvaluation,
    StackDiff, TreeDiffSummary,
};
pub use parser::{
    aggregate_folded_batch, aggregate_folded_lines, parse_folded_batch, parse_folded_line,
    parse_folded_lines, round_two_decimals, utc_now_iso, FoldedRecord, ParseError, StackAggregate,
    StackCounter,
};

#[pymodule]
fn tachyonpulse_aggregator(m: &Bound<'_, PyModule>) -> PyResult<()> {
    bindings::register_module(m)
}
