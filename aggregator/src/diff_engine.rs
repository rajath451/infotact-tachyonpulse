//! Normalized baseline-vs-target differential flamegraph engine & blocker evaluator (FR-05).

use std::collections::{HashMap, HashSet};

use crate::parser::{
    aggregate_folded_batch, aggregate_folded_lines, round_two_decimals, ParseError, StackAggregate,
};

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

/// Normalized Commit A vs Commit B differential summary returned by `diff_folded_trees`.
#[derive(Debug, Clone, PartialEq)]
pub struct TreeDiffSummary {
    pub diffs: Vec<StackDiff>,
    pub baseline_total_samples: u64,
    pub target_total_samples: u64,
    pub regression_count: usize,
    pub improvement_count: usize,
    pub unchanged_count: usize,
    pub max_regression_pct: f64,
    pub max_improvement_pct: f64,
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

/// Avoid IEEE-754 negative zero (`-0.0`) after rounding floating-point deltas.
fn normalize_zero(value: f64) -> f64 {
    if value == 0.0 {
        0.0
    } else {
        value
    }
}

/// Format a normalized diff percentage (`-100.0..=100.0`) with an explicit `+%` / `-%` sign (`FR-05`).
pub fn format_delta_pct(delta_pct: f64) -> String {
    if !delta_pct.is_finite() {
        return "N/A".to_owned();
    }
    let clamped = delta_pct.clamp(-100.0, 100.0);
    let rounded = normalize_zero(round_two_decimals(clamped));
    if rounded > 0.0 {
        format!("+{rounded:.2}%")
    } else if rounded < 0.0 {
        format!("{rounded:.2}%")
    } else {
        "0.00%".to_owned()
    }
}

/// Build normalized percentage map (`0.0..=100.0`) from stack aggregates.
/// Uses sample counts when present so inputs with differing capture durations compare fairly.
fn normalized_pct_map(items: &[StackAggregate]) -> HashMap<&str, f64> {
    let total_samples: u64 = items
        .iter()
        .fold(0u64, |acc, item| acc.saturating_add(item.sample_count));
    let mut map: HashMap<&str, f64> = HashMap::with_capacity(items.len());
    if total_samples > 0 {
        let denom = total_samples as f64;
        for item in items {
            let pct = ((item.sample_count as f64) / denom) * 100.0;
            *map.entry(item.stack.as_str()).or_insert(0.0) += pct;
        }
    } else {
        for item in items {
            let safe_pct = if item.percentage.is_finite() {
                item.percentage.clamp(0.0, 100.0)
            } else {
                0.0
            };
            *map.entry(item.stack.as_str()).or_insert(0.0) += safe_pct;
        }
    }
    map
}

/// Compare baseline (Commit A) vs target (Commit B) aggregated percentages for regressions.
/// Normalizes shares so trees collected with different total sample counts remain comparable.
pub fn diff_aggregates(baseline: &[StackAggregate], target: &[StackAggregate]) -> Vec<StackDiff> {
    let base_map = normalized_pct_map(baseline);
    let target_map = normalized_pct_map(target);

    let all_stacks: HashSet<&str> = base_map
        .keys()
        .copied()
        .chain(target_map.keys().copied())
        .collect();

    let mut diffs: Vec<StackDiff> = all_stacks
        .into_iter()
        .map(|stack| {
            let b_raw = *base_map.get(stack).unwrap_or(&0.0);
            let t_raw = *target_map.get(stack).unwrap_or(&0.0);
            let b_pct = normalize_zero(round_two_decimals(b_raw));
            let t_pct = normalize_zero(round_two_decimals(t_raw));
            // Subtract raw normalized percentages first to prevent double-rounding drift.
            let delta = normalize_zero(round_two_decimals(t_raw - b_raw));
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

fn summarize_diffs(
    baseline: &[StackAggregate],
    target: &[StackAggregate],
    min_abs_delta_pct: f64,
) -> TreeDiffSummary {
    let baseline_total_samples = baseline.iter().map(|s| s.sample_count).sum();
    let target_total_samples = target.iter().map(|s| s.sample_count).sum();

    let mut diffs = diff_aggregates(baseline, target);
    if min_abs_delta_pct > 0.0 {
        diffs.retain(|d| d.delta_pct.abs() >= min_abs_delta_pct);
    }

    let mut regression_count = 0usize;
    let mut improvement_count = 0usize;
    let mut unchanged_count = 0usize;
    let mut max_regression_pct = 0.0f64;
    let mut max_improvement_pct = 0.0f64;

    for diff in &diffs {
        match diff.status.as_str() {
            "regression" => {
                regression_count += 1;
                if diff.delta_pct > max_regression_pct {
                    max_regression_pct = diff.delta_pct;
                }
            }
            "improvement" => {
                improvement_count += 1;
                let magnitude = -diff.delta_pct;
                if magnitude > max_improvement_pct {
                    max_improvement_pct = magnitude;
                }
            }
            _ => {
                unchanged_count += 1;
            }
        }
    }

    TreeDiffSummary {
        diffs,
        baseline_total_samples,
        target_total_samples,
        regression_count,
        improvement_count,
        unchanged_count,
        max_regression_pct: round_two_decimals(max_regression_pct),
        max_improvement_pct: round_two_decimals(max_improvement_pct),
    }
}

/// Normalize and diff Commit A (`baseline_batches`) vs Commit B (`target_batches`) folded arrays.
pub fn diff_folded_trees(
    baseline_batches: &[String],
    target_batches: &[String],
    min_abs_delta_pct: f64,
) -> Result<TreeDiffSummary, ParseError> {
    if !min_abs_delta_pct.is_finite() || min_abs_delta_pct < 0.0 {
        return Err(ParseError::new("min_abs_delta_pct must be >= 0"));
    }
    let baseline = aggregate_folded_batch(baseline_batches)?;
    let target = aggregate_folded_batch(target_batches)?;
    Ok(summarize_diffs(&baseline, &target, min_abs_delta_pct))
}

/// Convenience helper diffing multi-line baseline vs target folded-stack strings.
pub fn diff_folded_strings(
    baseline_raw: &str,
    target_raw: &str,
    min_abs_delta_pct: f64,
) -> Result<TreeDiffSummary, ParseError> {
    if !min_abs_delta_pct.is_finite() || min_abs_delta_pct < 0.0 {
        return Err(ParseError::new("min_abs_delta_pct must be >= 0"));
    }
    let baseline = aggregate_folded_lines(baseline_raw)?;
    let target = aggregate_folded_lines(target_raw)?;
    Ok(summarize_diffs(&baseline, &target, min_abs_delta_pct))
}
