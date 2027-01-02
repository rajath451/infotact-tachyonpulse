"""Week 4 Day 3 end-to-end integration test: FastAPI -> Sampler -> Aggregator -> WS -> Schema."""

import asyncio
import json
from pathlib import Path
import unittest

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from aggregator.python_api import aggregate_stacks, diff_stacks
from sampler.formatter import to_folded_text, to_records
from sampler.hang_snapshot import HangSnapshotDumper
from sampler.modes import SamplingMode
from sampler.serializer import encode_batches
from simulator.main import app

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


class EndToEndPipelineTests(unittest.IsolatedAsyncioTestCase):
    """Verify full FastAPI -> Sampler -> Aggregator -> WebSocket -> Schema pipeline."""

    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def test_health_hang_route_and_hang_dump_schema(self) -> None:
        """Confirm GET /health and /health?hang=true work and hang_dump validates."""
        with TestClient(app) as client:
            ok_resp = client.get("/health")
            self.assertEqual(ok_resp.status_code, 200)
            self.assertEqual(ok_resp.json()["status"], "healthy")

            hang_resp = client.get("/health?hang=true&hang_seconds=0.05")
            self.assertEqual(hang_resp.status_code, 200)
            self.assertTrue(hang_resp.json()["hang_simulated"])
            self.assertEqual(hang_resp.json()["hang_seconds"], 0.05)

            too_long = client.get("/health?hang=true&hang_seconds=99")
            self.assertEqual(too_long.status_code, 422)

        snap = HangSnapshotDumper().capture_snapshot(reason="health_check_timeout")
        envelope = {
            "event": "hang_dump",
            "timestamp": snap["timestamp"],
            "data": snap,
        }
        self.validator.validate(snap)
        self.validator.validate(envelope)

    def test_regression_diff_and_websocket_ingest_pipeline(self) -> None:
        """Confirm Commit A vs B diffing + sampler batch ingest + /ws/profile schema."""
        # 1. Aggregate Commit A vs Commit B stacks via aggregator.python_api
        base_lines = to_folded_text(
            to_records(["uvicorn.main;regression.trigger_cpu;_commit_a_fast_path 20"])
        )
        reg_lines = to_folded_text(
            to_records([
                "uvicorn.main;regression.trigger_cpu;_commit_a_fast_path 20",
                "uvicorn.main;regression.trigger_cpu;_commit_b_regression_path 40",
            ])
        )
        base_aggs = aggregate_stacks(base_lines, pid=1234, mode=SamplingMode.CPU.value)
        reg_aggs = aggregate_stacks(reg_lines, pid=1234, mode=SamplingMode.CPU.value)
        self.assertGreater(len(base_aggs), 0)
        self.assertGreater(len(reg_aggs), len(base_aggs))
        diff = diff_stacks(base_lines, reg_lines)
        self.assertGreater(diff["regression_count"], 0)

        # 2. Verify live FastAPI endpoints + /telemetry/ingest + /ws/profile
        with TestClient(app) as client:
            r_base = client.post("/regression/cpu", json={"commit": "baseline", "iterations": 50})
            r_reg = client.post(
                "/regression/cpu",
                json={"commit": "regression", "iterations": 50, "regression_multiplier": 3},
            )
            r_blk = client.post("/stress/block")
            self.assertEqual(r_base.status_code, 200)
            self.assertEqual(r_reg.status_code, 200)
            self.assertEqual(r_blk.status_code, 200)

            batches = list(encode_batches(to_records([reg_lines.splitlines()[1]]), pid=1234))
            ing = client.post("/telemetry/ingest", json={"batches": batches})
            self.assertEqual(ing.status_code, 202)

            with client.websocket_connect("/ws/profile") as ws:
                msg = ws.receive_json()
                self.validator.validate(msg)
                self.assertEqual(msg["event"], "status")
                self.assertEqual(msg["data"]["status"], "connected")


if __name__ == "__main__":
    unittest.main()
