//! Compatibility facade re-exporting parser and differential engine APIs.

pub use crate::diff_engine::{
    check_blocker, diff_aggregates, diff_folded_strings, diff_folded_trees, BlockerEvaluation,
    StackDiff, TreeDiffSummary,
};
pub use crate::parser::{
    aggregate_folded_batch, aggregate_folded_lines, parse_folded_batch, parse_folded_line,
    parse_folded_lines, round_two_decimals, utc_now_iso, FoldedRecord, ParseError, StackAggregate,
    StackCounter,
};
