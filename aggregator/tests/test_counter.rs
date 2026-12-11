//! Integration tests for TachyonPulse Rust folded-stack parser, counter, and blocker logic.

use std::fmt::Write;
use tachyonpulse_aggregator::counter::{
    aggregate_folded_lines, check_blocker, diff_aggregates, parse_folded_lines, StackCounter,
};

#[test]
fn test_parse_valid_empty_comments_and_thread_ids() {
    let raw = "\n# comment line\n\ntid:9548;uvicorn.run;app.browse 12\nworker;db_query 8\n";
    let parsed = parse_folded_lines(raw).expect("valid folded lines should parse");
    assert_eq!(parsed.len(), 2);
    assert_eq!(parsed[0].thread_id, Some(9548));
    assert_eq!(parsed[0].frames, vec!["uvicorn.run", "app.browse"]);
    assert_eq!(parsed[0].sample_count, 12);

    assert_eq!(parsed[1].thread_id, None);
    assert_eq!(parsed[1].frames, vec!["worker", "db_query"]);
    assert_eq!(parsed[1].sample_count, 8);
}

#[test]
fn test_empty_input_returns_empty_aggregates() {
    assert!(parse_folded_lines("").unwrap().is_empty());
    assert!(parse_folded_lines("   \n# only comment\n").unwrap().is_empty());
    assert!(aggregate_folded_lines("").unwrap().is_empty());
}

#[test]
fn test_malformed_lines_return_errors() {
    for bad in [
        "missing_count",
        "a;b;c 0",
        "a;b;c -3",
        "a;b;c not_a_number",
        ";;; 5",
    ] {
        assert!(
            parse_folded_lines(bad).is_err(),
            "expected error for malformed line: {bad:?}"
        );
    }
}

#[test]
fn test_duplicate_stack_aggregation_and_percentages() {
    let raw = "\
tid:101;main;handle_order;query_db 3
tid:202;main;handle_order;query_db 2
main;health 5
";
    let aggs = aggregate_folded_lines(raw).expect("aggregation should succeed");
    assert_eq!(aggs.len(), 2);

    assert_eq!(aggs[0].stack, "main;handle_order;query_db");
    assert_eq!(aggs[0].sample_count, 5);
    assert!((aggs[0].percentage - 50.0).abs() < 1e-6);

    assert_eq!(aggs[1].stack, "main;health");
    assert_eq!(aggs[1].sample_count, 5);
    assert!((aggs[1].percentage - 50.0).abs() < 1e-6);
}

#[test]
fn test_100k_plus_folded_lines_accuracy() {
    let total_lines: usize = 120_000;
    let mut buf = String::with_capacity(total_lines * 42);
    for idx in 0..total_lines {
        let route = idx % 20;
        let _ = writeln!(buf, "tid:{};uvicorn;fastapi;route_{route} 2", 100 + (idx % 4));
    }

    let mut counter = StackCounter::new();
    let parsed_lines = counter
        .add_folded_lines(&buf)
        .expect("120k lines should aggregate cleanly");

    assert_eq!(parsed_lines, total_lines);
    assert_eq!(counter.total_samples(), (total_lines as u64) * 2);
    assert_eq!(counter.unique_stacks(), 20);

    let summary = counter.summarize();
    assert_eq!(summary.len(), 20);
    for item in &summary {
        assert_eq!(item.sample_count, 12_000);
        assert!((item.percentage - 5.0).abs() < 1e-6);
    }
    let pct_sum: f64 = summary.iter().map(|s| s.percentage).sum();
    assert!((pct_sum - 100.0).abs() < 1e-4);
}

#[test]
fn test_blocker_threshold_and_regression_diff() {
    assert!(check_blocker("app.py:fast:10", 18.0, 20.0, 50.0).unwrap().is_none());

    let warn = check_blocker("app.py:medium:20", 25.5, 20.0, 50.0)
        .unwrap()
        .expect("expected warning alert");
    assert_eq!(warn.severity, "warning");

    let crit = check_blocker("app.py:slow:30", 64.2, 20.0, 50.0)
        .unwrap()
        .expect("expected critical alert");
    assert_eq!(crit.severity, "critical");

    assert!(check_blocker("", 30.0, 20.0, 50.0).is_err());

    let baseline = aggregate_folded_lines("main;a 8\nmain;b 2").unwrap();
    let target = aggregate_folded_lines("main;a 5\nmain;b 5").unwrap();
    let diffs = diff_aggregates(&baseline, &target);
    assert_eq!(diffs.len(), 2);
    assert_eq!(diffs[0].delta_pct.abs(), 30.0);
}
