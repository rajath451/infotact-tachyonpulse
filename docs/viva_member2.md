# TachyonPulse — Member 2 (Track A) Final Viva Notes

**Role:** Member 2 — Track A (`Rust/PyO3 Aggregator Core`, `sys.monitoring` Event-Loop Blocker Detector, Privacy/Privilege Guard & Zero-Edit ASGI Launcher)  
**Branch:** `sanskruti` | **Requirements Covered:** `FR-04`, `FR-05`, `NFR-01`, `NFR-02`, `NFR-03`, `NFR-04`, `NFR-05`

---

## 1. End-to-End Member 2 Architecture Overview

1. **Zero-Edit Attachment (`aggregator/launcher.py`):**
   - Launches any ASGI app (`python -m aggregator.launcher simulator.main:app --port 8000`) without modifying target source code (`NFR-02`).
   - Loads `CoroBlockerHook` (`record_slices=False` in serving mode to keep memory bounded) before starting `uvicorn`, flushes JSON alerts to `--alerts-out`, and cleans up `sys.monitoring` tool IDs on shutdown.
2. **Coroutine Blocker Detection (`sampler/blocker_hook.py`, `aggregator/blocker_timer.py`, `aggregator/blocker_filter.py`, `aggregator/alert_emitter.py`):**
   - Uses Python 3.12+ PEP 669 **`sys.monitoring`** (running on Python 3.15).
   - Tracks coroutine lifecycle events: `PY_START`, `PY_RESUME`, **`PY_THROW`** (resuming via exception/cancellation into `except`/`finally`), `PY_YIELD`, `PY_RETURN`, and **`PY_UNWIND`**.
   - **Self-slice timing (`self_ns = total_ns - child_ns`):** Subtracts awaited child/I/O time so slow `await asyncio.sleep(...)` calls never cause false positives; only synchronous CPU/blocking stalls (`time.sleep`, heavy sync compute) directly inside the coroutine breach the threshold (`> 20ms` warning, `>= 50ms` critical).
   - **Cooldown deduplication (`BlockerCooldownTracker`):** Suppresses repeated alerts within `cooldown_ms` while tracking `total_blocks`, `emitted_alerts`, `suppressed_alerts`, and `max_duration_ms`.
3. **High-Speed Rust/PyO3 Aggregator & Normalized Regression Diff (`aggregator/src/` + `aggregator/python_api.py` + `aggregator/snapshot_processor.py`):**
   - **`parser.rs`:** Lock-free folded-stack parser supporting `[tid:<id>;]frame1;frame2 <count>`, single-frame trimming (`add_frames`), `saturating_add` safety, and zero-count baselines (`parse_folded_line_allow_zero`).
   - **`lib.rs`:** Tolerant streaming recovery (`PartialAggregationReport`, `aggregate_folded_lines_tolerant`, `aggregate_folded_batch_tolerant`) that continues past malformed lines while bounding captured errors (`DEFAULT_MAX_CAPTURED_ERRORS = 8`) (`NFR-03`).
   - **`diff_engine.rs`:** Normalizes Commit A (baseline) vs Commit B (target) sample counts into percentages (`pct = count / total_samples * 100`), computes `delta_pct = t_raw - b_raw` before rounding (`round_two_decimals`), prevents IEEE-754 `-0.0` via `normalize_zero()`, and formats clamped deltas (`-100.0..=100.0`) with explicit `+%` / `-%` (`"N/A"` on `NaN`/`inf`) (`FR-05`).
   - **Rust vs Python Parity (`snapshot_processor.py`):** Uses identical raw percentage normalization and half-away-from-zero rounding (`_round_two`) so Python fallback output matches Rust `diff_folded_trees` with zero `0.01` rounding drift.
4. **Privacy & OS Privilege Guard (`aggregator/security_guard.py`):**
   - **`strip_local_variables()` & `sanitize_text()` (`NFR-05`):** Preserves safe LLM counters (`SAFE_METRIC_KEYS` such as `max_tokens`, `total_tokens`) and `file:func:lineno` stack labels while stripping sensitive keys (`f_locals`, `request_body`, `payload`, `headers`, `cookies`, camelCase/hyphen variants like `accessToken`, `x-api-key`, `privateKey`) and redacting inline `pwd=`, quoted secrets, JSON secrets, `Cookie:` headers, `Bearer` tokens, and URL credentials (`postgres://user:pass@host`).
   - **`check_ptrace_scope()` & `safe_detach_hook()`:** Evaluates Linux Yama `/proc/sys/kernel/yama/ptrace_scope` (`0..3`) cleanly (graceful `platform_default` fallback on Windows) and releases `tachyonpulse*` `sys.monitoring` tool IDs on shutdown.

---

## 2. Likely Viva Questions & Crisp Answers

### Q1: How does `CoroBlockerHook` stay below the `< 2%` NFR-01 overhead target?
- Non-coroutine synchronous functions (`(code.co_flags & 0x180) == 0`) immediately return `sys.monitoring.DISABLE` from `_on_enter` / `_on_exit`, so CPython skips callbacks on helper functions after the first invocation.
- `_on_unwind()` and `_on_throw()` convert `DISABLE` to `None` because CPython raises `ValueError` if `DISABLE` is returned from `PY_UNWIND` or `PY_THROW`.
- Fast exits check `self_ns > _threshold_ns` with pure integer nanosecond arithmetic without acquiring `threading.Lock` or building alert dicts.

### Q2: Why does `diff_engine.rs` normalize by percentage instead of comparing raw sample counts?
- Commit A and Commit B can have different profiling durations or total sample counts (e.g., `100` samples vs `1,000` samples). Comparing `pct = count / total_samples * 100` makes shares directly comparable (`70/100` vs `700/1000` -> `0.00%` unchanged).
- Computing `t_raw - b_raw` before rounding avoids double-rounding `0.01%` drift (e.g., `33.334%` -> `33.336%` has raw delta `+0.002%` -> `0.00%`, not `+0.01%`).

### Q3: Why did we need `PY_THROW` and `deque(maxlen=...)` in Week 4 hardening?
- If an `asyncio` task is cancelled or times out and then blocks synchronously inside `except asyncio.CancelledError:` or `finally:`, it resumes via `PY_THROW` rather than `PY_START`/`PY_RESUME`. Registering `_on_throw` ensures post-cancellation stalls are still detected.
- Bounding `CoroBlockerHook.slice_durations_ms`, `ProfilerSession._session_samples`, `ProfilerSession._session_alerts`, and `LiveTelemetryBridge._pending_external_lines` with `collections.deque(maxlen=...)` prevents unbounded RAM growth during long live runs.

### Q4: How do you prevent secrets from leaking in alerts, frames, and external telemetry?
- `extract_safe_frame_labels()` reads only `co_filename`, `co_name`, and `f_lineno` (never `f_locals`), and `telemetry_bridge.clean_folded_line()` runs `sanitize_text()` on every incoming folded-stack line while rejecting invalid lines (`;;; 5`, count `< 1`) with HTTP `422`.
