"""Dec 16 unit tests: >20ms blocker accuracy, zero false positives on fast awaits, and launcher."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest

import jsonschema

from aggregator.alert_emitter import AlertEmitter
from aggregator.blocker_filter import BlockerFilter
from aggregator.blocker_timer import BlockerTimer
from aggregator.launcher import build_arg_parser, launch_asgi_app, load_target_app
from sampler.blocker_hook import CoroBlockerHook

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.json"


def _load_schema() -> dict:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestBlockerAlertsAccuracy(unittest.IsolatedAsyncioTestCase):
    """Validates >20ms detection accuracy, zero false positives, and zero-edit launcher."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.validator = jsonschema.Draft202012Validator(_load_schema())

    def assert_valid_schema(self, payload: dict) -> None:
        self.validator.validate(payload)
        datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    async def test_zero_false_positives_on_fast_awaits(self) -> None:
        async def fast_leaf(delay_sec: float) -> int:
            await asyncio.sleep(delay_sec)
            return 1

        async def fast_parent() -> int:
            # Total awaited wall time (~120ms) exceeds threshold_ms=50ms, yet sync slices stay <5ms.
            results = await asyncio.gather(*(fast_leaf(0.060) for _ in range(4)))
            await fast_leaf(0.060)
            return sum(results)

        with CoroBlockerHook(pid=1601, threshold_ms=50.0, critical_ms=100.0) as hook:
            total = await fast_parent()

        self.assertEqual(total, 4)
        self.assertEqual(hook.alerts, [])

        # Confirm BlockerFilter rejects below-threshold (19.9ms) and exact boundary (20.0ms).
        blk_filter = BlockerFilter(threshold_ms=20.0, critical_ms=50.0)
        filtered = blk_filter.filter_events(
            [
                {"coroutine": "app.py:fast_leaf:10", "duration_ms": 0.4, "pid": 1601},
                {"coroutine": "app.py:near_ok:12", "duration_ms": 19.9, "pid": 1601},
                {"coroutine": "app.py:edge_ok:14", "duration_ms": 20.0, "pid": 1601},
            ]
        )
        self.assertEqual(filtered, [])

    async def test_accurate_warning_and_critical_detection_above_20ms(self) -> None:
        emitted: list[dict] = []
        # Use wide separation (28ms vs 90ms @ critical=80ms) so OS sleep jitter never flips warning->critical.
        with BlockerTimer(pid=1602, threshold_ms=20.0, critical_ms=80.0) as timer:
            async def healthy_fast() -> None:
                await asyncio.sleep(0.005)

            async def warning_stall() -> None:
                time.sleep(0.028)

            async def critical_stall() -> None:
                time.sleep(0.090)

            await healthy_fast()
            await warning_stall()
            await critical_stall()

        filtered = BlockerFilter(threshold_ms=20.0, critical_ms=80.0).filter_events(timer.get_events())
        emitter = AlertEmitter(pid=1602, threshold_ms=20.0, critical_ms=80.0, sink_fn=emitted.extend)
        ws_messages = emitter.emit_batch(filtered, as_websocket=True)

        by_coro = {msg["data"]["coroutine"]: msg["data"] for msg in ws_messages}
        self.assertFalse(any("healthy_fast" in name for name in by_coro))

        warn_matches = [item for name, item in by_coro.items() if "warning_stall" in name]
        crit_matches = [item for name, item in by_coro.items() if "critical_stall" in name]
        self.assertEqual(len(warn_matches), 1)
        self.assertEqual(len(crit_matches), 1)

        self.assertEqual(warn_matches[0]["severity"], "warning")
        self.assertGreater(warn_matches[0]["duration_ms"], 20.0)
        self.assertEqual(crit_matches[0]["severity"], "critical")
        self.assertGreaterEqual(crit_matches[0]["duration_ms"], 80.0)

        for msg in ws_messages:
            self.assert_valid_schema(msg)

        # Deterministic check at default thresholds (20ms warning / 50ms critical).
        default_filter = BlockerFilter(threshold_ms=20.0, critical_ms=50.0)
        det = default_filter.filter_events(
            [
                {"coroutine": "app.py:ok:1", "duration_ms": 20.0, "pid": 1602},
                {"coroutine": "app.py:warn:2", "duration_ms": 25.0, "pid": 1602},
                {"coroutine": "app.py:crit:3", "duration_ms": 50.0, "pid": 1602},
            ]
        )
        self.assertEqual([(d["coroutine"], d["severity"]) for d in det], [("app.py:warn:2", "warning"), ("app.py:crit:3", "critical")])

    def test_zero_edit_launcher_attaches_and_saves_sanitized_alerts(self) -> None:
        mod_name = "_temp_unmodified_asgi_target"

        async def unmodified_app(scope: dict, _receive: object, _send: object) -> None:
            if scope.get("path") == "/fast":
                await asyncio.sleep(0.004)
            else:
                time.sleep(0.032)

        temp_mod = types.ModuleType(mod_name)
        temp_mod.app = unmodified_app  # type: ignore[attr-defined]
        sys.modules[mod_name] = temp_mod

        try:
            loaded = load_target_app(f"{mod_name}:app")
            self.assertIs(loaded, unmodified_app)

            parser = build_arg_parser()
            parsed = parser.parse_args(["--app", f"{mod_name}:app", "--port", "9090", "--no-hook"])
            self.assertTrue(parsed.no_hook)
            self.assertEqual(parsed.port, 9090)
            pos_parsed = parser.parse_args([f"{mod_name}:app", "--port", "8080"])
            self.assertEqual(pos_parsed.target, f"{mod_name}:app")

            with self.assertRaises(ValueError):
                load_target_app("invalid_spec_without_colon")

            def fake_uvicorn_runner(asgi_app: object, **_kwargs: object) -> None:
                async def _drive() -> None:
                    await asgi_app({"path": "/fast"}, None, None)  # type: ignore[misc]
                    await asgi_app({"path": "/block"}, None, None)  # type: ignore[misc]

                asyncio.run(_drive())

            with tempfile.TemporaryDirectory() as tmp_dir:
                out_file = Path(tmp_dir) / "alerts.json"
                alerts = launch_asgi_app(
                    app_spec=f"{mod_name}:app",
                    threshold_ms=20.0,
                    critical_ms=50.0,
                    enable_hook=True,
                    alerts_out=out_file,
                    runner=fake_uvicorn_runner,
                )
                self.assertGreaterEqual(len(alerts), 1)
                self.assertTrue(out_file.exists())
                saved = json.loads(out_file.read_text(encoding="utf-8"))
                self.assertEqual(len(saved), len(alerts))
                self.assertTrue(
                    any("unmodified_app" in item["coroutine"] for item in saved)
                )

                baseline_alerts = launch_asgi_app(
                    app_spec=f"{mod_name}:app",
                    enable_hook=False,
                    runner=fake_uvicorn_runner,
                )
                self.assertEqual(baseline_alerts, [])
        finally:
            sys.modules.pop(mod_name, None)

    async def test_non_async_exception_unwind_never_disables_py_unwind_hook(self) -> None:
        def sync_helper_raises() -> None:
            raise RuntimeError("transient non-async error")

        async def caller_with_caught_sync_error() -> None:
            try:
                sync_helper_raises()
            except RuntimeError:
                pass

        async def blocking_52ms_coro() -> None:
            time.sleep(0.052)

        with CoroBlockerHook(pid=1603, threshold_ms=20.0, critical_ms=50.0) as hook:
            # Verify _on_unwind never returns DISABLE on non-coroutine code objects (Python 3.12+ safety).
            self.assertIsNone(hook._on_unwind(sync_helper_raises.__code__, 0, RuntimeError("err")))
            await caller_with_caught_sync_error()
            await blocking_52ms_coro()

        critical_alerts = [a for a in hook.alerts if "blocking_52ms_coro" in a["coroutine"]]
        self.assertEqual(len(critical_alerts), 1)
        self.assertEqual(critical_alerts[0]["severity"], "critical")
        self.assertGreaterEqual(critical_alerts[0]["duration_ms"], 50.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
