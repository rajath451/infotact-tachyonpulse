"""Python unit tests verifying Week 3 Day 4/5 python_api wrappers and Rust diff parity."""

from __future__ import annotations

import json
from pathlib import Path
import random
import unittest

import jsonschema

from aggregator.python_api import (
    aggregate_stacks,
    benchmark_large_dataset,
    diff_stacks,
    format_diff_report,
    is_rust_available,
)

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestPythonApiAndDiffEngine(unittest.TestCase):
    """Validates identical, regressed, and improved stack tree diffs across Python and Rust."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def test_identical_trees_normalized_across_different_sample_counts(self) -> None:
        baseline = ["tid:101;uvicorn.run;checkout 75", "tid:102;uvicorn.run;health 25"]
        target = ["tid:201;uvicorn.run;checkout 750", "tid:202;uvicorn.run;health 250"]

        res = diff_stacks(baseline, target, use_rust=False)
        self.assertEqual(res["backend"], "python")
        self.assertEqual(res["baseline_total_samples"], 100)
        self.assertEqual(res["target_total_samples"], 1000)
        self.assertEqual(res["regression_count"], 0)
        self.assertEqual(res["improvement_count"], 0)
        self.assertEqual(res["unchanged_count"], 2)
        self.assertEqual(res["max_regression_pct"], 0.0)
        self.assertEqual(res["max_improvement_pct"], 0.0)
        self.assertTrue(all(item["status"] == "unchanged" for item in res["diffs"]))

    @unittest.skipIf(not is_rust_available(), "tachyonpulse_aggregator Rust extension is not installed")
    def test_rust_identical_and_regressed_improved_parity(self) -> None:
        baseline = [
            "main;slow_route;sleep_block 60",
            "main;fast_route 40",
        ]
        target = [
            "main;slow_route;sleep_block 20",
            "main;fast_route 50",
            "main;new_regression;heavy_json 30",
        ]

        py_res = diff_stacks(baseline, target, use_rust=False)
        rust_res = diff_stacks(baseline, target, use_rust=True)
        self.assertEqual(rust_res["backend"], "rust")
        self.assertEqual(rust_res["diffs"], py_res["diffs"])
        self.assertEqual(rust_res["regression_count"], 2)
        self.assertEqual(rust_res["improvement_count"], 1)
        self.assertEqual(rust_res["max_regression_pct"], 30.0)
        self.assertEqual(rust_res["max_improvement_pct"], 40.0)

        ident = diff_stacks(
            ["tid:1;uvicorn.run;checkout 75", "tid:2;uvicorn.run;health 25"],
            ["tid:3;uvicorn.run;checkout 750", "tid:4;uvicorn.run;health 250"],
            use_rust=True,
        )
        self.assertEqual(ident["backend"], "rust")
        self.assertEqual(ident["regression_count"], 0)
        self.assertEqual(ident["improvement_count"], 0)
        self.assertEqual(ident["unchanged_count"], 2)

        filtered = diff_stacks(baseline, target, min_abs_delta_pct=25.0, use_rust=True)
        self.assertEqual(len(filtered["diffs"]), 2)
        self.assertTrue(all(abs(item["delta_pct"]) >= 25.0 for item in filtered["diffs"]))

    def test_regressed_and_improved_trees_python_backend(self) -> None:
        baseline = [
            "main;slow_route;sleep_block 60",
            "main;fast_route 40",
        ]
        target = [
            "main;slow_route;sleep_block 20",
            "main;fast_route 50",
            "main;new_regression;heavy_json 30",
        ]

        py_res = diff_stacks(baseline, target, use_rust=False)
        self.assertEqual(py_res["backend"], "python")
        self.assertEqual(py_res["regression_count"], 2)
        self.assertEqual(py_res["improvement_count"], 1)
        self.assertEqual(py_res["max_regression_pct"], 30.0)
        self.assertEqual(py_res["max_improvement_pct"], 40.0)

        report = format_diff_report(py_res, top_n=5)
        self.assertEqual(report["top_regressions"][0]["stack"], "main;new_regression;heavy_json")
        self.assertEqual(report["top_improvements"][0]["stack"], "main;slow_route;sleep_block")

        filtered = diff_stacks(baseline, target, min_abs_delta_pct=25.0, use_rust=False)
        self.assertEqual(len(filtered["diffs"]), 2)
        self.assertTrue(all(abs(item["delta_pct"]) >= 25.0 for item in filtered["diffs"]))

    def test_aggregate_stacks_validation_and_schema(self) -> None:
        self.assertEqual(aggregate_stacks([], pid=10, mode="wall", use_rust=False), [])
        self.assertEqual(aggregate_stacks("  \n", pid=10, mode="cpu", use_rust=False), [])

        rows = aggregate_stacks(
            ["tid:1;api;work 6", "tid:2;api;work 4", "api;ping 10"],
            pid=7070,
            mode="cpu",
            use_rust=False,
        )
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.validator.validate(row)
            self.assertEqual(row["mode"], "cpu")
            self.assertEqual(row["pid"], 7070)

        with self.assertRaises(ValueError):
            aggregate_stacks(["a;b 1"], pid=0, mode="wall")
        with self.assertRaises(ValueError):
            aggregate_stacks(["a;b 1"], pid=1, mode="invalid_mode")
        with self.assertRaises(ValueError):
            diff_stacks(["a;b 1"], ["a;b 1"], min_abs_delta_pct=-0.5)

    @unittest.skipIf(not is_rust_available(), "tachyonpulse_aggregator Rust extension is not installed")
    def test_rust_aggregate_and_large_dataset_benchmark_smoke(self) -> None:
        rows = aggregate_stacks(
            ["tid:1;api;work 6", "tid:2;api;work 4", "api;ping 10"],
            pid=7070,
            mode="cpu",
            use_rust=True,
        )
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.validator.validate(row)

        bench = benchmark_large_dataset(line_count=2000, rounds=2, compare_python=True)
        self.assertTrue(bench["rust_available"])
        self.assertEqual(bench["line_count"], 2000)
        self.assertEqual(bench["rounds"], 2)
        self.assertGreater(bench["python_agg_median_ms"], 0.0)
        self.assertGreater(bench["rust_agg_median_ms"], 0.0)
        self.assertGreater(bench["rust_diff_median_ms"], 0.0)
        self.assertGreater(bench["rust_speedup_x"], 0.0)

    @unittest.skipIf(not is_rust_available(), "tachyonpulse_aggregator Rust extension is not installed")
    def test_rust_and_python_randomized_diff_parity(self) -> None:
        """Verify Python fallback diff_stacks matches Rust diff_folded_trees without 0.01 rounding drift."""
        # Fractional drift case: 33.334% -> 33.336% (raw delta +0.002% rounds to 0.0).
        frac_base = ["main;route_x 33334", "main;other 66666"]
        frac_target = ["main;route_x 33336", "main;other 66664"]
        rust_frac = diff_stacks(frac_base, frac_target, use_rust=True)
        py_frac = diff_stacks(frac_base, frac_target, use_rust=False)
        rust_frac.pop("backend")
        py_frac.pop("backend")
        self.assertEqual(rust_frac, py_frac)

        rng = random.Random(42)
        stacks = ["a;b", "a;c", "d;e", "f;g", "h;i", "j;k", "l;m"]
        for _ in range(200):
            base = "\n".join(f"{s} {rng.randint(1, 97)}" for s in rng.sample(stacks, rng.randint(1, 7)))
            target = "\n".join(f"{s} {rng.randint(1, 97)}" for s in rng.sample(stacks, rng.randint(1, 7)))
            rust_out = diff_stacks(base, target, use_rust=True)
            py_out = diff_stacks(base, target, use_rust=False)
            rust_out.pop("backend")
            py_out.pop("backend")
            self.assertEqual(rust_out, py_out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
