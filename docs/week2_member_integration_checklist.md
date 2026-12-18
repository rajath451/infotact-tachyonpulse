# TachyonPulse – Week 2 Member Integration Checklist

**Date:** December 17, 2026  
**Project:** `D:\infotact-tachyonpulse`  
**Base Branch:** `origin/main` (`783a290`)  
**Team Lead Branch:** `rajath` (`2e5729c`)

---

## 1. Branch & PR Overview

| Member | Branch | Latest Commit | Ahead of `origin/main` | PR / Merge Readiness |
| --- | --- | --- | --- | --- |
| **Team Lead – Rajath** | `origin/rajath` | `2e5729c` | 7 commits (`5361ea4`..`2e5729c`) | Ready for PR (all tests/verifications run) |
| **Member 1 – Aditi** | `origin/Aditi` | `ca039b8` | 8 commits (`74b85a7`..`ca039b8`) | **Blocked** (`2` test errors + filename typo + missing deliverables) |
| **Member 2 – Sanskruti** | `origin/sanskruti` | `c8fae63` | 24 commits (`537b7e0`..`c8fae63`) | **Ready** (`55 passed, 5 skipped` Rust; minor `README.md` conflict with Anmol) |
| **Member 4 – Anmol-Singh** | `origin/Anmol-Singh` | `ce71bdf` | 7 commits (`a96ebed`..`ce71bdf`) | **Blocked on rebase/merge** (branched pre-PRs #1/#2/#4; deletes backend/sampler/docs if merged raw!) |

---

## 2. Member 1 – Aditi (`origin/Aditi` @ `ca039b8`)

**Test Run (`python -m unittest discover -s sampler/tests -v`):** `Ran 22 tests in 0.142s — FAILED (errors=2, skipped=1)`

| Action Plan / Expected Item | Actual File on `origin/Aditi` | Classification | Evidence / Notes |
| --- | --- | --- | --- |
| `async_inspector.py` | *Not present* | **MISSING** | Not implemented on `origin/Aditi`. |
| `async_walker.py` | *Not present* | **MISSING** | Not implemented on `origin/Aditi`. |
| `async_formatter.py` | `sampler/formaatter.py` | **MISSING** / **NEEDS INTEGRATION** | Typo filename `formaatter.py`; causes `AttributeError: module 'sampler.formatter' has no attribute 'split_by_kind' / 'summarize'` in `test_async_samples.py`. Also still has `# TODO: match these names with docs/schema.json` and `KEY_COUNT = "count"`. |
| `fault_handler.py` | `sampler/safe_attach.py` *(commit `4ca6627`)* | **PRESENT BUT NOT TESTED** | Fault-tolerant attach wrapper with retries exists under `sampler/safe_attach.py`; no dedicated unit test imports it. |
| `test_async_walker.py` | `sampler/tests/test_async_samples.py` | **NEEDS INTEGRATION** | 7/9 tests pass, 2 error due to `formaatter.py` filename mismatch. |
| `cli.py` | `sampler/cli.py` | **PRESENT AND TESTED** | Added `--async-aware` and `--async-mode` flags (`4d3627e`, `ca039b8`); `TestCli` passes. |
| `sampler/attacher.py` | `sampler/attacher.py` | **PRESENT AND TESTED** | Passes `async_aware`/`async_mode` (`ecf848b`); `TestAttacherCommand` passes. |
| `sampler/modes.py` | `sampler/modes.py` | **PRESENT AND TESTED** | Added async-aware flag helpers (`74b85a7`); `TestModes` passes. |
| `sampler/dumper.py` | `sampler/dumper.py` | **PRESENT BUT NOT TESTED** | One-shot stack dumper (`c35fa5d`); no unit test exercises `dumper.py`. |
| `sampler/README.md` | *Not present* | **MISSING** | No `sampler/README.md` on `origin/Aditi`. |

**Schema Compatibility:** `sampler/formaatter.py` uses `"count"`, float `time.time()`, and `"samples"` rather than `docs/schema.json` (`folded_stack`, `sample_count`, UTC ISO 8601).

---

## 3. Member 2 – Sanskruti (`origin/sanskruti` @ `c8fae63`)

**Test Run (`python -m pytest tests -v`):** `55 passed, 5 skipped in 39.90s` (`0` failures; 5 skipped are compiled Rust PyO3 tests).

| Action Plan / Expected Item | Actual File on `origin/sanskruti` | Classification | Evidence / Notes |
| --- | --- | --- | --- |
| `blocker_timer.py` | `aggregator/blocker_timer.py` | **PRESENT AND TESTED** | Tested in `tests/test_week2_blocker_pipeline.py`. |
| `blocker_filter.py` | `aggregator/blocker_filter.py` | **PRESENT AND TESTED** | Tested in `tests/test_week2_blocker_pipeline.py`. |
| `alert_emitter.py` | `aggregator/alert_emitter.py` | **PRESENT AND TESTED** | Tested in `tests/test_week2_blocker_pipeline.py`. |
| `security_guard.py` | `aggregator/security_guard.py` | **PRESENT AND TESTED** | Tested in `tests/test_security_guard.py` (ptrace_scope, secret stripping). |
| `test_blocker_alerts.py` | `tests/test_blocker_alerts.py` | **PRESENT AND TESTED** | 4/4 tests pass. |
| Rust integration (`aggregator/src/*`) | `aggregator/src/lib.rs`, `counter.rs`, `tests/test_counter.rs` | **PRESENT BUT NOT TESTED** | Present from Week 1; 5 PyO3 tests skipped locally (`cargo`/`maturin` not installed). |
| `aggregator/README.md` | `aggregator/README.md` | **PRESENT AND TESTED** | Added in `6e69eb3`. |
| `README.md` | `README.md` | **CONFLICT** | Modified on both `origin/sanskruti` and `origin/Anmol-Singh`. |
| Additional Week 2 files | `aggregator/launcher.py`, `docs/week2_capture.json`, `docs/day7-overhead-results.md`, `docs/test-status.md`, `requirements.txt` (`+jsonschema`, `+pytest`) | **PRESENT AND TESTED** | All Python tests pass; `docs/week2_capture.json` aligns with `docs/schema.json`. |

---

## 4. Member 4 – Anmol-Singh (`origin/Anmol-Singh` @ `ce71bdf`)

**Build & Lint (`dashboard/`):** `npm ci` (`0`), `npm run build` (`vite build`, `518ms`, `0`), `npm run lint` (`eslint .`, `0`).

| Action Plan / Expected Item | Actual File on `origin/Anmol-Singh` | Classification | Evidence / Notes |
| --- | --- | --- | --- |
| `ViewTabs.jsx` | `dashboard/src/components/ViewTabs.jsx` | **PRESENT AND TESTED** | Builds and lints cleanly (`bf02493`). |
| `AsyncFlame.jsx` | `dashboard/src/components/AsyncFlame.jsx` | **PRESENT AND TESTED** | Builds and lints cleanly (`8eaed9e`). |
| `AlertCard.jsx` | *Not present as separate file* | **MISSING** / **NEEDS INTEGRATION** | Alert card UI (`culprit`, `overrun`, stack trace) was added inside `dashboard/src/components/AlertPanel.jsx` (`36f3b32`), not a standalone `AlertCard.jsx`. |
| `frameMatcher.js` | `dashboard/src/utils/frameMatcher.js` | **PRESENT AND TESTED** | Click-to-highlight from blocker alerts (`1ded8df`). |
| `week2_capture.json` | `dashboard/src/mocks/week2_capture.json` | **PRESENT AND TESTED** | Validated in `760a059` (`metadata`, `stack_aggregates`, `blocker_alerts`, `websocket_messages`). |
| `ErrorBoundary.jsx` | `dashboard/src/components/ErrorBoundary.jsx` | **PRESENT AND TESTED** | Builds and lints cleanly (`ce71bdf`). |
| `dashboard/README.md` | `dashboard/README.md` | **PRESENT AND TESTED** | Added in `a96ebed`/`ce71bdf`. |
| Branch base / repo deletions | `D aggregator/*`, `D sampler/*`, `D simulator/*`, `D docs/schema.json`, `D tests/*`, `M README.md` | **CONFLICT** | `origin/Anmol-Singh` never merged `origin/main` after Week 1 PRs #1/#2/#4; must merge `origin/main` into `Anmol-Singh` (keeping `dashboard/` and preserving `main`'s `aggregator/`, `sampler/`, `simulator/`, `docs/`, `tests/`) before PR! |

---

## 5. Team Lead – Rajath (`origin/rajath` @ `2e5729c`)

| Item | File(s) | Classification | Evidence / Notes |
| --- | --- | --- | --- |
| `LiveTelemetryBridge` | `simulator/telemetry_bridge.py`, `simulator/ws_mock_server.py`, `simulator/main.py`, `tests/test_live_telemetry_integration.py` | **PRESENT AND TESTED** | Commit `5361ea4`; `5/5` integration tests + live WS verified against `docs/schema.json`. |
| Benchmark scripts & reports | `simulator/benchmark.py`, `docs/benchmarks_baseline.md`, `docs/benchmarks_profiled.md`, `docs/benchmark_repeatability.md` | **PRESENT AND TESTED** | Commits `08ba5b7`, `2e5729c`; 3×60s baseline + 60s Python 3.15 PID sampler run executed. |
| Blocker verification (Gate 1) | `simulator/verify_gate1.py`, `docs/acceptance_gate1.md` | **PRESENT AND TESTED** | Commit `3301530`; verified `blockers.py:trigger_event_loop_blocker:81` (`50.667` ms) against `docs/schema.json`. |
| Acceptance Gate 1 report | `docs/acceptance_gate1_report.md` | **PRESENT AND TESTED** | Commit `2e5729c`. |

---

## 6. Exact Code to Collect from Each Member

1. **From `origin/rajath` (Merge 1st):**
   - `simulator/telemetry_bridge.py`, `simulator/ws_mock_server.py`, `simulator/main.py`, `simulator/benchmark.py`, `simulator/verify_gate1.py`, `tests/test_live_telemetry_integration.py`, `docs/acceptance_gate1*.md`, `docs/benchmark*.md`, `docs/day7-week1-review.md`.
2. **From `origin/sanskruti` (Merge 2nd):**
   - `aggregator/blocker_timer.py`, `aggregator/blocker_filter.py`, `aggregator/alert_emitter.py`, `aggregator/security_guard.py`, `aggregator/launcher.py`, `aggregator/overhead_benchmark.py`, `aggregator/README.md`, `sampler/blocker_detector.py`, `sampler/blocker_hook.py`, `requirements.txt` (`+jsonschema`, `+pytest`), `tests/test_*.py`, `docs/week2_capture.json`, `docs/day7-overhead-results.md`, `docs/test-status.md`, `README.md`.
3. **From `origin/Anmol-Singh` (Merge 3rd — ONLY after merging `main` into `Anmol-Singh`):**
   - Collect ONLY `dashboard/` (replacing `frontend/` on `main`) and resolve `README.md` with `sanskruti`'s `README.md`. **Do NOT** accept the branch's deletions of `aggregator/`, `sampler/`, `simulator/`, `docs/`, `requirements.txt`, or `tests/`.
4. **From `origin/Aditi` (Merge 4th — ONLY after fixes):**
   - Collect `sampler/attacher.py`, `sampler/cli.py`, `sampler/modes.py`, `sampler/dumper.py`, `sampler/safe_attach.py`, `sampler/tests/test_async_samples.py`, and the corrected formatter:
     - **Must fix first:** Rename/merge `sampler/formaatter.py` → `sampler/formatter.py` (preserving `to_folded_stack_records` & `docs/schema.json` alignment so `test_async_samples.py` and `test_sampler.py` both pass), and decide if `async_inspector.py` / `async_walker.py` / `sampler/README.md` are still needed.
