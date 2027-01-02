//! Integration tests verifying Rust differential flamegraph accuracy (Week 3 Day 5, FR-05).

use tachyonpulse_aggregator::diff_engine::{
    diff_aggregates, diff_folded_strings, diff_folded_trees, format_delta_pct,
};
use tachyonpulse_aggregator::parser::{
    aggregate_folded_batch_allow_zero, aggregate_folded_lines, StackAggregate,
};
use tachyonpulse_aggregator::aggregate_folded_batch_tolerant;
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

#[test]
fn test_double_rounding_drift_and_negative_zero_prevented() {
    // 33.334% -> 33.336% has a raw delta of +0.002%, which must round to 0.0 (unchanged), not +0.01%.
    let baseline = vec!["main;route_x 33334".to_string(), "main;other 66666".to_string()];
    let target = vec!["main;route_x 33336".to_string(), "main;other 66664".to_string()];
    let no_drift = diff_folded_trees(&baseline, &target, 0.0).expect("raw-delta diff failed");
    let route_x = no_drift
        .diffs
        .iter()
        .find(|d| d.stack == "main;route_x")
        .expect("route_x should be present");
    assert_eq!(route_x.baseline_pct, 33.33);
    assert_eq!(route_x.target_pct, 33.34);
    assert_eq!(route_x.delta_pct, 0.0);
    assert_eq!(route_x.status, "unchanged");

    // 33.334% -> 33.332% (-0.002%) must produce +0.0 (not IEEE-754 -0.0).
    let target_neg = vec!["main;route_x 33332".to_string(), "main;other 66668".to_string()];
    let no_neg_zero = diff_folded_trees(&baseline, &target_neg, 0.0).expect("neg-zero diff failed");
    for entry in &no_neg_zero.diffs {
        assert_eq!(entry.delta_pct, 0.0);
        assert!(entry.delta_pct.is_sign_positive());
    }

    assert_eq!(format_delta_pct(12.5), "+12.50%");
    assert_eq!(format_delta_pct(-5.0), "-5.00%");
    assert_eq!(format_delta_pct(-0.001), "0.00%");
    assert_eq!(format_delta_pct(f64::NAN), "N/A");
    assert_eq!(format_delta_pct(f64::INFINITY), "N/A");
    assert_eq!(format_delta_pct(f64::NEG_INFINITY), "N/A");
    assert_eq!(format_delta_pct(1e12), "+100.00%");
    assert_eq!(format_delta_pct(-1e12), "-100.00%");
}

#[test]
fn test_single_frame_stacks_and_empty_vs_populated_trees() {
    let added = diff_folded_trees(&[], &["  main;;  5".to_string()], 0.0)
        .expect("empty baseline vs single-frame target failed");
    assert_eq!(added.regression_count, 1);
    assert_eq!(added.diffs[0].stack, "main");
    assert_eq!(added.diffs[0].baseline_pct, 0.0);
    assert_eq!(added.diffs[0].target_pct, 100.0);
    assert_eq!(added.diffs[0].delta_pct, 100.0);
    assert_eq!(format_delta_pct(added.diffs[0].delta_pct), "+100.00%");

    let removed = diff_folded_trees(&["main 10".to_string()], &[], 0.0)
        .expect("single-frame baseline vs empty target failed");
    assert_eq!(removed.improvement_count, 1);
    assert_eq!(removed.diffs[0].delta_pct, -100.0);
    assert_eq!(format_delta_pct(removed.diffs[0].delta_pct), "-100.00%");
}

#[test]
fn test_zero_baseline_counts_allow_zero_diff() {
    let base_zero = aggregate_folded_batch_allow_zero(&[
        "main;new_route 0".to_string(),
        "main;existing 0".to_string(),
    ])
    .expect("zero-count baseline should parse cleanly");
    assert_eq!(base_zero.len(), 2);
    assert!(base_zero.iter().all(|item| item.sample_count == 0 && item.percentage == 0.0));

    let target = aggregate_folded_lines("main;new_route 75\nmain;existing 25").unwrap();
    let diffs = diff_aggregates(&base_zero, &target);
    assert_eq!(diffs.len(), 2);
    assert_eq!(diffs[0].stack, "main;new_route");
    assert_eq!(diffs[0].delta_pct, 75.0);
    assert_eq!(diffs[0].status, "regression");
    assert_eq!(format_delta_pct(diffs[0].delta_pct), "+75.00%");
    assert_eq!(diffs[1].stack, "main;existing");
    assert_eq!(diffs[1].delta_pct, 25.0);
    assert_eq!(format_delta_pct(diffs[1].delta_pct), "+25.00%");
}

#[test]
fn test_tolerant_partial_read_recovery_and_clamp_safety() {
    let report = aggregate_folded_batch_tolerant(&[
        "tid:1;api;ok 8\nbroken_partial_line".to_string(),
        "api;health 2".to_string(),
    ]);
    assert_eq!(report.accepted_lines, 2);
    assert_eq!(report.skipped_lines, 1);
    assert_eq!(report.sample_errors.len(), 1);
    assert_eq!(report.aggregates[0].stack, "api;ok");
    assert_eq!(report.aggregates[0].percentage, 80.0);

    let weird_base = vec![StackAggregate {
        stack: "weird".to_string(),
        sample_count: 0,
        percentage: 180.0,
    }];
    let nan_target = vec![StackAggregate {
        stack: "weird".to_string(),
        sample_count: 0,
        percentage: f64::NAN,
    }];
    let clamped = diff_aggregates(&weird_base, &nan_target);
    assert_eq!(clamped[0].baseline_pct, 100.0);
    assert_eq!(clamped[0].target_pct, 0.0);
    assert_eq!(clamped[0].delta_pct, -100.0);
    assert_eq!(clamped[0].status, "improvement");
}
