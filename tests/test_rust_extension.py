"""Python verification tests for the Rust/PyO3 tachyonpulse_aggregator extension."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

import jsonschema

try:
    import tachyonpulse_aggregator as rust_agg
except ImportError:  # pragma: no cover - only when maturin extension has not been built yet
    rust_agg = None

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


@unittest.skipIf(rust_agg is None, "tachyonpulse_aggregator PyO3 extension is not installed")
class TestRustPyO3Extension(unittest.TestCase):
    """Validates Python import, parsing, HashMap aggregation, and blocker checks via PyO3."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def test_parse_and_aggregate_with_duplicates_and_schema(self) -> None:
        raw = "\n# header comment\ntid:101;uvicorn;app;checkout 3\ntid:202;uvicorn;app;checkout 2\nuvicorn;health 5\n"
        parsed = rust_agg.parse_folded_lines(raw)
        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]["thread_id"], 101)
        self.assertEqual(parsed[0]["frames"], ["uvicorn", "app", "checkout"])

        aggs = rust_agg.aggregate_folded_lines(raw, pid=5050, mode="wall")
        self.assertEqual(len(aggs), 2)
        self.assertEqual(aggs[0]["stack"], "uvicorn;app;checkout")
        self.assertEqual(aggs[0]["sample_count"], 5)
        self.assertAlmostEqual(aggs[0]["percentage"], 50.0, places=2)

        for item in aggs:
            self.validator.validate(item)

    def test_empty_and_malformed_inputs(self) -> None:
        self.assertEqual(rust_agg.parse_folded_lines(""), [])
        self.assertEqual(rust_agg.aggregate_folded_lines("  \n# empty\n"), [])

        with self.assertRaises(ValueError):
            rust_agg.parse_folded_lines("no_count_field")
        with self.assertRaises(ValueError):
            rust_agg.aggregate_folded_lines("a;b;c 0")
        with self.assertRaises(ValueError):
            rust_agg.aggregate_folded_lines("a;b;c 5", pid=1, mode="invalid_mode")

    def test_rust_stack_counter_100k_lines_and_blocker(self) -> None:
        counter = rust_agg.StackCounter(pid=6060, mode="cpu")
        lines = "\n".join(f"tid:{idx % 4};main;worker_{idx % 10} 2" for idx in range(100_000))
        added = counter.add_folded_lines(lines)
        self.assertEqual(added, 100_000)
        self.assertEqual(counter.total_samples(), 200_000)
        self.assertEqual(counter.unique_stacks(), 10)

        summary = counter.summarize()
        self.assertEqual(len(summary), 10)
        self.assertAlmostEqual(summary[0]["percentage"], 10.0, places=2)

        self.assertIsNone(rust_agg.evaluate_blocker("app.py:fast:1", 12.0))
        alert = rust_agg.evaluate_blocker("app.py:slow:9", 58.5, pid=6060)
        self.assertEqual(alert["severity"], "critical")
        self.assertEqual(alert["threshold_ms"], 20.0)
        self.validator.validate(alert)


if __name__ == "__main__":
    unittest.main(verbosity=2)
