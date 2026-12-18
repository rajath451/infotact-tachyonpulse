# TachyonPulse — Verified Test Status (Post-`main` Sync)

**Date Verified:** 2026-12-18  
**Environment:** Windows (`win32`), Python `3.15.2`, `pytest 9.2.0`, `fastapi 0.168.2`, `uvicorn 0.58.0`, `locust 2.48.0`, Rust `rustc 1.100.1` / `cargo 1.100.1` (`D:\rust\`)

---

## 1. Full Python Test Suite (`pytest tests -v`)

Command executed at repository root (`D:\infotact-tachyonpulse`):

```powershell
python -m pytest tests -v
```

**Observed Result:** **`61 passed, 4 failed in 22.27s`** (`65 collected`, `0 skipped`)

### Passing Member 2 & Integration Modules (**43 / 43 Passed**)

- `tests/test_blocker.py` (3 passed — Day 7 Rust/Python JSON schema match)
- `tests/test_blocker_alerts.py` (4 passed — `>20ms`/`>=50ms` accuracy, zero false positives on fast awaits, zero-edit `aggregator.launcher`, `PY_UNWIND` non-async regression check)
- `tests/test_blocker_cooldown.py` (4 passed — cooldown throttling & offender summary)
- `tests/test_blocker_hook.py` (4 passed — `sys.monitoring` PEP 669 attribution & folded parser)
- `tests/test_end_to_end_integration.py` (2 passed — full async/hang/stream/diff pipeline & paired median `< 2%` NFR-01 synthetic I/O-heavy benchmark)
- `tests/test_fault_tolerance.py` (4 passed — unwind/cancellation recovery, idempotent start/stop, malformed batch isolation, streamer retry)
- `tests/test_hang_snapshot.py` (2 passed — timeout hang dump & `ProfilerSession`)
- `tests/test_role3_backend.py` (5 passed — async profiler, blocker detector, performance analyzer, snapshot diff)
- `tests/test_rust_extension.py` (3 passed — compiled `tachyonpulse_aggregator` PyO3 tests including 100k folded lines & malformed inputs)
- `tests/test_security_guard.py` (4 passed — `ptrace_scope` policies, secret/`f_locals` redaction, safe hook detachment)
- `tests/test_telemetry_streamer.py` (3 passed — periodic WebSocket streaming, multi-thread `tid:` parsing, transport error recovery)
- `tests/test_week2_blocker_pipeline.py` (2 passed — modular `BlockerTimer -> BlockerFilter -> AlertEmitter` pipeline)
- `tests/test_window_aggregator.py` (3 passed — 10,000-line stress, `ResourceTracker` CPU/RAM metrics, schema validation)

### `main` Branch Simulator & Telemetry Modules (**18 Passed, 4 Failed**)

- `tests/test_simulator_health.py` (3 passed, 0 failed)
- `tests/test_live_telemetry_integration.py` (4 passed, 1 failed — `test_real_sampler_and_blocker_forwarding_validates_schema` passed)
- `tests/test_simulator_blockers.py` (4 passed, 1 failed)
- `tests/test_simulator_stress.py` (4 passed, 1 failed)
- `tests/test_simulator_ws.py` (3 passed, 1 failed)

#### Exact 4 Pre-Existing Failures Observed (Route-Registration Checks on `simulator.main:app`)

1. `tests/test_live_telemetry_integration.py::LiveTelemetryIntegrationTests::test_live_and_mock_routes_registered`  
   `AssertionError: '/ws/stream' not found in set()`
2. `tests/test_simulator_blockers.py::SimulatorBlockerTests::test_all_expected_routes_registered`  
   `AssertionError: 'POST' not found in set()` (at `/stress/cpu`)
3. `tests/test_simulator_stress.py::SimulatorStressTests::test_stress_routes_registered`  
   `AssertionError: 'POST' not found in set()` (at `/stress/cpu`)
4. `tests/test_simulator_ws.py::SimulatorWebSocketTests::test_ws_route_and_rest_routes_registered`  
   `AssertionError: '/ws/stream' not found in set()`

---

## 2. Rust Unit & Integration Tests (`cargo test --tests`)

Command executed inside `aggregator/`:

```powershell
cargo test --tests
```

**Observed Result:** **`6 passed; 0 failed; 0 ignored`** (`0.41s`)

- `unittests src\lib.rs`: `0 passed; 0 failed` (`0.00s`)
- `tests\test_counter.rs`: **`6 passed; 0 failed`** (`0.41s`):
  - `test_empty_input_returns_empty_aggregates` ... `ok`
  - `test_malformed_lines_return_errors` ... `ok`
  - `test_duplicate_stack_aggregation_and_percentages` ... `ok`
  - `test_blocker_threshold_and_regression_diff` ... `ok`
  - `test_parse_valid_empty_comments_and_thread_ids` ... `ok`
  - `test_100k_plus_folded_lines_accuracy` ... `ok`
