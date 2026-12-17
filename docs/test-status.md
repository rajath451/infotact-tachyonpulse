# TachyonPulse — Verified Test Status (`sanskruti` branch)

**Date Verified:** 2026-12-17  
**Environment:** Windows (`win32`), Python `3.15.2`, `pytest 9.2.0`, Rust `rustc 1.100.1` / `cargo 1.100.1` (`D:\rust\`)

---

## 1. Python + PyO3 Test Suite (`pytest tests -v`)

Command executed at repository root (`D:\infotact-tachyonpulse`):

```powershell
python -m pytest tests -v
```

**Observed Result:** **`43 passed in 22.23s`** (`0 failed`, `0 skipped`; confirmed `43 passed in 21.71s` on repeat run) across all 13 Member 2 & integration test modules:

- `tests/test_blocker.py` (3 passed — Day 7 JSON schema parity between Rust and Python)
- `tests/test_blocker_alerts.py` (4 passed — `>20ms`/`>=50ms` accuracy, zero false positives on fast awaits, zero-edit `aggregator.launcher`, `PY_UNWIND` non-async regression check)
- `tests/test_blocker_cooldown.py` (4 passed — cooldown throttling & per-coroutine offender summary)
- `tests/test_blocker_hook.py` (4 passed — `sys.monitoring` PEP 669 coroutine attribution & folded parser)
- `tests/test_end_to_end_integration.py` (2 passed — full async/hang/stream/diff pipeline & synthetic median `< 2%` NFR-01 benchmark)
- `tests/test_fault_tolerance.py` (4 passed — exception unwind, idempotent start/stop, malformed input isolation, streamer retry recovery)
- `tests/test_hang_snapshot.py` (2 passed — timeout hang dump & `ProfilerSession` orchestration)
- `tests/test_role3_backend.py` (5 passed — core async profiler, blocker detector, performance analyzer, snapshot diff)
- `tests/test_rust_extension.py` (3 passed — compiled `tachyonpulse_aggregator` PyO3 tests including 100k folded lines & malformed input)
- `tests/test_security_guard.py` (4 passed — `ptrace_scope` policies, secret/`f_locals` redaction, safe hook detachment)
- `tests/test_telemetry_streamer.py` (3 passed — periodic WebSocket streaming, multi-thread `tid:` parsing, transport error recovery)
- `tests/test_week2_blocker_pipeline.py` (2 passed — modular `BlockerTimer -> BlockerFilter -> AlertEmitter` pipeline)
- `tests/test_window_aggregator.py` (3 passed — 10,000-line stress, `ResourceTracker` CPU/RAM metrics, schema validation)

> Note: On hosts without Rust/`maturin` installed, the 5 Rust PyO3 tests skip automatically (`38 passed, 5 skipped`). Team Lead simulator route tests (`test_simulator_*` from `main`) are tracked separately under `simulator/`.

---

## 2. Rust Unit & Integration Tests (`cargo test --tests`)

Command executed inside `aggregator/`:

```powershell
cargo test --tests
```

**Observed Result:** **`6 passed; 0 failed; 0 ignored`** (`1.57s` execution after `1m 38s` compile)

- `unittests src\lib.rs`: `0 passed; 0 failed` (`0.00s`)
- `tests\test_counter.rs`: **`6 passed; 0 failed`** (`1.57s`):
  - `test_blocker_threshold_and_regression_diff` ... `ok`
  - `test_duplicate_stack_aggregation_and_percentages` ... `ok`
  - `test_parse_valid_empty_comments_and_thread_ids` ... `ok`
  - `test_empty_input_returns_empty_aggregates` ... `ok`
  - `test_malformed_lines_return_errors` ... `ok`
  - `test_100k_plus_folded_lines_accuracy` ... `ok`

---

## 3. NFR-01 (`< 2%` Overhead) Proof Status

- **Synthetic Benchmark (`tests/test_end_to_end_integration.py`):** Median verdict (`overhead_pct <= 2.0`) **PASS**.
- **Live FastAPI + Locust 60-second Load Benchmark (`docs/day7-overhead-results.md`):** Planned next run on `simulator/main.py` using `aggregator.launcher` (`--no-hook` vs hooked, `locust -f simulator/locustfile.py --headless -u 20 -r 5 -t 60s`).

---

## 4. Week 2 Static Snapshot Export (`docs/week2_capture.json`)

- Exported a live Track A snapshot (`docs/week2_capture.json`) from `ProfilerSession` + compiled Rust `tachyonpulse_aggregator` + `sys.monitoring` (`7` `stack_aggregate` entries covering async + thread stacks, `2` `blocker_alert` entries, `14` `websocket_messages`), validated strictly against `docs/schema.json` (Draft 2020-12).
