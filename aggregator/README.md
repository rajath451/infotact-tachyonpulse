# TachyonPulse Aggregator & Blocker Core (`Member 2 — Track A`)

This package implements the **Rust/PyO3 folded-stack aggregation core** (`NFR-04`), the **Week 2 modular event-loop blocker detection pipeline** (`FR-04`), **privacy & privilege guards** (`NFR-05`), and the **zero-edit ASGI launcher** (`aggregator.launcher`).

---

## 1. Module Architecture

| Module | Purpose |
| :--- | :--- |
| `src/counter.rs`, `src/lib.rs` | Compiled Rust/PyO3 crate (`tachyonpulse_aggregator`) for folded-stack parsing, `HashMap` aggregation, percentage calculation, blocker threshold evaluation, and Commit A vs B regression diffing |
| `snapshot_processor.py` | Python wrapper that dispatches folded-stack batches to compiled Rust when available (clean Python fallback otherwise) and builds `docs/schema.json` WebSocket envelopes |
| `window_aggregator.py` | 2-second batching window flushing `stack_update`, `blocker_alert`, and `status` envelopes |
| `performance_analyzer.py` | Percentile lag stats (`p50`/`p95`/`p99`), CPU/RAM `ResourceTracker`, and NFR-01 overhead calculation |
| `overhead_benchmark.py` | Paired baseline vs profiled benchmark reporting `median` (`overhead_pct`), `round_overheads_pct`, and `min_overhead_pct` diagnostics (verdict evaluated strictly on `median`) |
| `profiler_session.py`, `telemetry_streamer.py` | Unified lifecycle coordinator (`CoroBlockerHook` + `AsyncStackProfiler` + `WindowAggregator` + `HangSnapshotDumper`) and periodic async emitter |
| `blocker_timer.py` | Week 2 monotonic nanosecond timing hook (`time.perf_counter_ns()`) wrapping `CoroBlockerHook` |
| `blocker_filter.py` | Configurable `> threshold_ms` (`20ms` warning / `50ms` critical) filter + cooldown deduplication (`suppressed_count`, `offender_summary`) |
| `alert_emitter.py` | Formats filtered events into `docs/schema.json` `blocker_alert` / `websocketMessage` JSON with `file:function:line` parsing and fault-tolerant delivery (`errors_caught`) |
| `security_guard.py` | Linux `ptrace_scope` (`0/1/2/3`) posture checks, secret & `f_locals` redaction (`[REDACTED]`), and crash-safe `safe_detach_hook()` |
| `launcher.py` | Zero-edit ASGI runner (`python -m aggregator.launcher simulator.main:app`) attaching `CoroBlockerHook` without modifying target app source code |

---

## 2. `sys.monitoring` Overhead Characteristics (`FR-04` / `NFR-01`)

TachyonPulse's coroutine blocker detector uses **`sys.monitoring`** (introduced in **Python 3.12 via PEP 669**), running on **Python 3.15** alongside Python 3.15's new `profiling.sampling` module.

How overhead is minimized toward the **`< 2%` NFR-01 design target**:

1. **Zero instrumentation on non-coroutines (`sys.monitoring.DISABLE`):**
   - `_on_enter` and `_on_exit` inspect `code.co_flags & 0x180` (`CO_COROUTINE | CO_ITERABLE_COROUTINE`). Synchronous helper functions immediately return `sys.monitoring.DISABLE`, so CPython disables future callbacks on those code objects after the first call.
   - Exception safety: CPython forbids returning `DISABLE` from exception-unwinding events (`PY_UNWIND`), which would raise `ValueError` and unregister the callback. `_on_unwind()` maps `DISABLE` to `None` so monitoring survives non-async exceptions cleanly.
2. **Self-slice isolation (`self_ns = total_ns - child_ns`):**
   - Only synchronous CPU/sleep time executed directly inside a coroutine frame between `PY_START`/`PY_RESUME` and `PY_YIELD`/`PY_RETURN`/`PY_UNWIND` counts toward the `> 20ms` threshold. Awaited `asyncio.sleep()` / I/O child time is subtracted out, preventing false positives on slow `await`s.
3. **Lock-free fast path:**
   - Fast coroutine exits check `self_ns > _threshold_ns` using pure integer nanosecond arithmetic without float conversion or acquiring `threading.Lock`. The lock and JSON alert builder run only on actual `> 20ms` stalls.
4. **Bounded memory in ASGI serving (`record_slices=False`):**
   - `aggregator.launcher` runs `CoroBlockerHook(..., record_slices=False)` so live HTTP traffic does not append per-request slice history indefinitely.
5. **Alert deduplication (`BlockerCooldownTracker`):**
   - Repeated blocks on the same offending coroutine within `cooldown_ms` increment `suppressed_alerts` and update `max_duration_ms` instead of flooding WebSocket consumers.

---

## 3. Mid Viva Technical Q&A Summary

- **Why is the NFR-01 benchmark verdict based on `median` instead of `min`?**
  - Evaluating `within_budget` on the `min` round can pass using a best-case outlier. Computing `within_budget = overhead_pct <= max_overhead_pct` on the **paired per-round median** gives an honest central tendency while keeping `min_overhead_pct` and `round_overheads_pct` strictly informational. (I/O-heavy synthetic check: most of each request is `asyncio.sleep`, so it verifies loop-level overhead only. The throughput evidence comes from the Locust runs in `docs/day7-overhead-results.md`.)
- **How does `aggregator.launcher` attach with zero target code edits?**
  - Passing `simulator.main:app` to `python -m aggregator.launcher` imports the target ASGI object dynamically, activates `CoroBlockerHook` before starting `uvicorn`, flushes sanitized JSON alerts live on breach detections, and releases `sys.monitoring` tool IDs on shutdown.
- **What was the `PY_UNWIND` bug and how was it resolved?**
  - Registering `_on_exit` directly on `ev.PY_UNWIND` returned `sys.monitoring.DISABLE` for non-coroutine functions unwinding through exceptions, which CPython disallows (`ValueError: Cannot disable PY_UNWIND events`). Wrapping `PY_UNWIND` in `_on_unwind()` converts `DISABLE` to `None`.
- **What does `check_ptrace_scope` do on Linux vs Windows?**
  - On Linux it reads `/proc/sys/kernel/yama/ptrace_scope` (`0`: same-UID allowed, `1`: descendant/root only, `2`: `CAP_SYS_PTRACE`/root, `3`: disabled). On Windows (where Yama does not exist), it cleanly reports `policy="platform_default"` and `allowed=True` while preserving `strip_local_variables` (`NFR-05`) secret redaction.

---

## 4. Build & Test Commands

```powershell
# Rust unit & integration tests (6 tests in tests/test_counter.rs)
cd aggregator
cargo test --tests --offline
maturin develop --release
cd ..

# Python + PyO3 test suite
python -m pytest tests -v

# Zero-edit FastAPI simulator launch (with blocker capture vs baseline)
python -m aggregator.launcher simulator.main:app --port 8000 --alerts-out blocker_alerts.json
python -m aggregator.launcher simulator.main:app --port 8000 --no-hook
```
