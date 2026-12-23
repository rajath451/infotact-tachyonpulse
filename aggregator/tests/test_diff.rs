//! Integration tests verifying Rust differential flamegraph accuracy (Week 3 Day 5, FR-05).

use tachyonpulse_aggregator::diff_engine::{
    diff_aggregates, diff_folded_strings, diff_folded_trees,
};
use tachyonpulse_aggregator::parser::aggregate_folded_lines;

#[test]
fn test_identical_trees_even_with_different_total_samples() {
    let baseline = vec![
        "tid:101;uvicorn.run;checkout;charge 70".to_string(),
        "tid:102;uvicorn.run;health 30".to_string(),
    ];
    // 10x larger sample total with identical relative proportions (70% / 30%).
    let target = vec![
        "tid:201;uvicorn.run;checkout;charge 700".to_string(),
        "tid:202;uvicorn.run;health 300".to_string(),
    ];

    let summary = diff_folded_trees(&baseline, &target, 0.0)
        .expect("identical scaled trees should diff cleanly");

    assert_eq!(summary.baseline_total_samples, 100);
    assert_eq!(summary.target_total_samples, 1000);
    assert_eq!(summary.regression_count, 0);
    assert_eq!(summary.improvement_count, 0);
    assert_eq!(summary.unchanged_count, 2);
    assert_eq!(summary.max_regression_pct, 0.0);
    assert_eq!(summary.max_improvement_pct, 0.0);
    assert!(summary.diffs.iter().all(|d| d.status == "unchanged" && d.delta_pct == 0.0));
}

#[test]
fn test_regressed_stack_tree_and_new_hot_path() {
    let baseline = vec![
        "main;route_a;db_query 50".to_string(),
        "main;health 50".to_string(),
    ];
    // route_a jumps 50% -> 60% (+10%), brand new slow_leak takes 20% (+20%), health drops 50% -> 20% (-30%).
    let target = vec![
        "main;route_a;db_query 60".to_string(),
        "main;route_b;slow_leak 20".to_string(),
        "main;health 20".to_string(),
    ];

    let summary = diff_folded_trees(&baseline, &target, 0.0).expect("regressed tree diff failed");
    assert_eq!(summary.regression_count, 2);
    assert_eq!(summary.improvement_count, 1);
    assert_eq!(summary.unchanged_count, 0);
    assert_eq!(summary.max_regression_pct, 20.0);
    assert_eq!(summary.max_improvement_pct, 30.0);

    // Sorted by |delta_pct| descending, then stack name.
    assert_eq!(summary.diffs[0].stack, "main;health");
    assert_eq!(summary.diffs[0].status, "improvement");
    assert_eq!(summary.diffs[0].delta_pct, -30.0);

    let new_reg = summary
        .diffs
        .iter()
        .find(|d| d.stack == "main;route_b;slow_leak")
        .expect("new regression stack should exist");
    assert_eq!(new_reg.baseline_pct, 0.0);
    assert_eq!(new_reg.target_pct, 20.0);
    assert_eq!(new_reg.delta_pct, 20.0);
    assert_eq!(new_reg.status, "regression");
}

#[test]
fn test_improved_stack_tree_and_removed_hotspot() {
    let baseline = vec![
        "main;legacy_sync_loop 60".to_string(),
        "main;render_home 40".to_string(),
    ];
    // legacy_sync_loop eliminated completely (-60%), render_home shifts cleanly to 100% (+60%).
    let target = vec!["main;render_home 40".to_string()];

    let summary = diff_folded_trees(&baseline, &target, 0.0).expect("improved tree diff failed");
    assert_eq!(summary.improvement_count, 1);
    assert_eq!(summary.regression_count, 1);
    assert_eq!(summary.max_improvement_pct, 60.0);

    let removed = summary
        .diffs
        .iter()
        .find(|d| d.stack == "main;legacy_sync_loop")
        .expect("removed hotspot should be recorded as improvement");
    assert_eq!(removed.baseline_pct, 60.0);
    assert_eq!(removed.target_pct, 0.0);
    assert_eq!(removed.delta_pct, -60.0);
    assert_eq!(removed.status, "improvement");
}

#[test]
fn test_min_abs_delta_threshold_empty_and_invalid_inputs() {
    let baseline = vec!["main;a 50".to_string(), "main;b 50".to_string()];
    let target = vec!["main;a 52".to_string(), "main;b 48".to_string()];

    // +2% / -2% deltas must be filtered out when threshold is 5.0%.
    let filtered = diff_folded_trees(&baseline, &target, 5.0).expect("threshold filter failed");
    assert!(filtered.diffs.is_empty());
    assert_eq!(filtered.regression_count, 0);
    assert_eq!(filtered.improvement_count, 0);

    let empty = diff_folded_trees(&[], &[], 0.0).expect("empty diff should succeed cleanly");
    assert!(empty.diffs.is_empty());
    assert_eq!(empty.baseline_total_samples, 0);
    assert_eq!(empty.target_total_samples, 0);

    assert!(diff_folded_trees(&baseline, &target, -1.0).is_err());
    assert!(diff_folded_trees(&["malformed_no_count".to_string()], &target, 0.0).is_err());
}

#[test]
fn test_diff_strings_and_aggregates_parity() {
    let base_raw = "tid:1;api;fetch 80\ntid:2;api;health 20\n";
    let target_raw = "tid:3;api;fetch 55\ntid:4;api;health 45\n";

    let str_summary = diff_folded_strings(base_raw, target_raw, 0.0).expect("string diff failed");
    let base_aggs = aggregate_folded_lines(base_raw).unwrap();
    let target_aggs = aggregate_folded_lines(target_raw).unwrap();
    let direct_diffs = diff_aggregates(&base_aggs, &target_aggs);

    assert_eq!(str_summary.diffs, direct_diffs);
    assert_eq!(str_summary.regression_count, 1);
    assert_eq!(str_summary.improvement_count, 1);
    assert_eq!(str_summary.max_regression_pct, 25.0);
    assert_eq!(str_summary.max_improvement_pct, 25.0);
}
