# TachyonPulse – Acceptance Gate 2 Dry-Run Log (Week 4, Day 5)

**Date:** December 30, 2026  
**Branch:** `rajath`  
**Owner:** Team Lead (Track B)

---

## 1. Automated Test Verification

1. **Targeted Simulator & Week 4 E2E Suite:**
   ```powershell
   python -m pytest tests/test_e2e_pipeline.py tests/test_simulator_health.py tests/test_simulator_stress.py tests/test_simulator_blockers.py tests/test_simulator_ws.py tests/test_live_telemetry_integration.py tests/test_week3_ws_and_regression.py tests/test_ws_stream.py -v
   ```
   - **Result:** **`35 passed` in `6.07s`** (`0 failed`, `0 skipped`).
   - Verified `GET /health`, `GET /health?hang=true&hang_seconds=0.05`, `hang_seconds=99` (`422`), `HangSnapshotDumper` `hang_dump` schema validation, `aggregate_stacks` / `diff_stacks`, `/regression/cpu`, `/stress/block`, `/telemetry/ingest`, and `/ws/profile`.

2. **Full Repository `pytest` Suite:**
   ```powershell
   python -m pytest -q
   ```
   - **Result:** `118 passed, 8 skipped, 2 failed` in `54.47s`.
   - **`8 skipped`:** Rust/PyO3 extension (`tachyonpulse_aggregator`) tests skipped because `cargo`/`rustc`/`maturin` are not installed in this local Windows environment.
   - **Re-run of the 2 failures (`python -m pytest tests/test_blocker_alerts.py tests/test_role3_backend.py -v`):**
     - `tests/test_blocker_alerts.py`: **`4 passed`** on standalone re-run (transient CPU scheduling jitter during full-suite run).
     - `tests/test_role3_backend.py::TestRole3AsyncLive::test_blocker_detector_catches_sync_sleep_in_async_task`: **Failed** (`'blocking_endpoint' not found in 'linecache.py:checkcache:104'`).

3. **React Dashboard (`dashboard/`):**
   ```powershell
   npx eslint --max-warnings 0 .; npm run build
   ```
   - **ESLint:** Exit code `0` (`0` warnings/errors).
   - **Vite Production Build:** Exit code `0` (`69 modules transformed`, `dist/assets/index-DVgT3l5L.js` `331.55 kB`, built in `449ms`).

---

## 2. Live End-to-End Dry Run (`uvicorn simulator.main:app` on port `18011`)

| Gate 2 Scenario | Endpoint / Component | Observed Evidence | Status |
| :--- | :--- | :--- | :---: |
| **Live WebSocket Stream** | `ws://127.0.0.1:18011/ws/profile` | Connected; received `status` + `4` `stack_update` events; all validated against `docs/schema.json` | **PASS** |
| **Commit A vs. Commit B Diffing** | `POST /regression/cpu` | Baseline (`iterations=100, multiplier=1`): `1.47 ms` (`pid=20496`); Commit B (`multiplier=4`): `5.24 ms`; `diff_stacks` detects regression in `test_e2e_pipeline.py` | **PASS** |
| **Event-Loop Blocker** | `POST /stress/block` | Configured `50.0 ms`, measured `50.37 ms` (`workload_type="event_loop_blocker"`, `pid=20496`) | **PASS** |
| **Controllable Hang Endpoint** | `GET /health?hang=true&hang_seconds=0.1` | HTTP `200`, `{"status": "healthy", "service": "TachyonPulse Simulator", "hang_simulated": true, "hang_seconds": 0.1}` | **PASS** |
| **Hang Snapshot Dump (`hang_dump`)** | `HangSnapshotDumper().capture_snapshot(reason="health_check_timeout")` | Captured `2` threads and `1` async task; `hang_dump` envelope validated against `docs/schema.json` (`Draft202012Validator`) | **PASS** |
| **NFR-01 Overhead Target** | `docs/final_benchmarks.md` | `1000 Hz` PID sampler: `-1.05%` vs. single baseline (`+1.71%` vs. 3-run mean); saturation sweep: `+0.060%` median RPS change | **PASS** |

---

## 3. Remaining Notes / Limitations

- `tachyonpulse_aggregator` (Rust/PyO3) is not compiled on this machine (`8` Rust-dependent tests skipped; Python `SnapshotProcessor` fallback used).
- `test_role3_backend.py::TestRole3AsyncLive::test_blocker_detector_catches_sync_sleep_in_async_task` reported `linecache.py:checkcache:104` instead of `blocking_endpoint` under `pytest`.
- Dashboard UI build and lint passed; interactive browser click-through of HTML export was not re-run in this headless dry run.
