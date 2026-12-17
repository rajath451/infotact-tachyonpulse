# TachyonPulse – Acceptance Gate 1 Proof Report (Mid-Review)

**Date:** December 16, 2026  
**Project:** `D:\infotact-tachyonpulse`  
**Branch:** `rajath` (`3301530`)  
**Sources:** `docs/benchmarks_baseline.md`, `docs/benchmark_repeatability.md`, `docs/benchmarks_profiled.md`, `docs/acceptance_gate1.md`, `simulator/verify_gate1.py`, `docs/schema.json`

---

## 1. Acceptance Status Breakdown

### Verified
- **60s Baseline & Repeatability (`docs/benchmarks_baseline.md`, `docs/benchmark_repeatability.md`):**
  - 3 identical 60s unprofiled runs (`-u 2 -r 1 --warmup 5 --duration 60`): `0.98`, `0.98`, `0.97` req/s (**avg `0.9767` req/s**, stdev `0.0058` req/s, `0` failures across `170` requests, p99 `200.0–220.0` ms).
- **External PID Sampler Attachment (`sampler/attacher.py`, `Python 3.15.2` `profiling.sampling`):**
  - `py -3.15 -m profiling.sampling --help` verified; `sampler/attacher.py` attached to the Python 3.15 `uvicorn` worker PID at `1000 Hz` for 60s and captured `68` unique folded-stack lines (`docs/benchmarks_profiled.md`).
- **Exact 50ms Blocker Coroutine Attribution (`simulator/verify_gate1.py`, `docs/acceptance_gate1.md`):**
  - Under `POST /stress/block` + `GET /health` load, `CoroBlockerHook` (`sys.monitoring`) identified `blockers.py:trigger_event_loop_blocker:81` at `50.667` ms (`severity: "critical"`).
- **Shared Schema Compliance (`docs/schema.json`):**
  - All `12` live WebSocket messages (`10` `stack_update`, `1` `blocker_alert`, `1` `status`) emitted on `ws://127.0.0.1:18004/ws/stream` passed `jsonschema.Draft202012Validator`.

### Partially Verified
- **`< 2%` Profiling Throughput Overhead (NFR-01):**
  - Profiled run (`Python 3.15.2`, `1000 Hz` Tachyon): `55` requests, `0` failures, `0.96` req/s, `259.0` ms p99, `4.13%` avg CPU, `57.68 MB` avg RSS.
  - Compared to single baseline (`0.95` req/s): `((0.95 - 0.96) / 0.95) * 100 = -1.05%`.
  - Compared to 3-run baseline mean (`0.9767` req/s): `((0.9767 - 0.96) / 0.9767) * 100 = +1.71%`.
  - **Why partially verified:** Both figures are `< 2%`, but `SimulatorUser` uses `between(1.0, 3.0)` wait time with `2` users (`~3–4%` server CPU), so the server is client-pacing-bound rather than CPU-saturated, and baseline ran on `Python 3.14.0` while profiled ran on `Python 3.15.2`.
- **Rust / PyO3 Native Aggregator (`aggregator/src/lib.rs`):**
  - Pure-Python fallback (`SnapshotProcessor`) is verified; native Rust compilation is not.

### Not Tested
- **Rust `cargo test` and `maturin` PyO3 wheel build:** `cargo`, `rustc`, and `maturin` are not installed in this environment.
- **High-saturation CPU-bound throughput overhead benchmark** (without `between(1.0, 3.0)` client think time).

### Failed
- **None** in the Day 5 repeatability runs (`0/170` HTTP failures) or `simulator/verify_gate1.py` (`PASS`, exit `0`).

---

## 2. Baseline vs. Profiled Comparison Table

| Metric | Baseline Mean (3×60s, Py 3.14.0) | Single Baseline (Py 3.14.0) | Profiled (1000 Hz, Py 3.15.2) |
| --- | ---: | ---: | ---: |
| Requests | `56.67` avg (`170` total) | `54` | `55` |
| Failures | `0` (`0.00%`) | `0` (`0.00%`) | `0` (`0.00%`) |
| RPS | `0.9767` (stdev `0.0058`) | `0.95` | `0.96` |
| p99 Latency | `212.33` ms avg (`200–220`) | `225.0` ms | `259.0` ms |
| Server Avg CPU | `3.17%` avg | `3.69%` | `4.13%` |
| Server Avg RSS | `56.68 MB` avg | `56.92 MB` | `57.68 MB` |

---

## 3. Actual Blocker JSON Evidence (from `simulator/verify_gate1.py`)

```json
{
  "event": "blocker_alert",
  "timestamp": "2026-12-15T15:00:46.172902Z",
  "data": {
    "type": "blocker_alert",
    "timestamp": "2026-12-15T15:00:46.172902Z",
    "pid": 18724,
    "duration_ms": 50.667,
    "threshold_ms": 20.0,
    "coroutine": "blockers.py:trigger_event_loop_blocker:81",
    "message": "Event loop blocked for 50.67ms (threshold 20.00ms) in blockers.py:trigger_event_loop_blocker:81",
    "severity": "critical"
  }
}
```

---

## 4. Limitations & Remaining Blockers

1. **Think-time-limited Locust workload:** `between(1.0, 3.0)` with `2` users caps RPS at `~0.98` req/s, leaving the server ~96% idle. A higher-concurrency / zero-wait CPU saturation test is needed for strict NFR-01 stress validation.
2. **Python version mismatch across baseline vs. profiled:** Re-running the unprofiled baseline under `Python 3.15.2` would eliminate interpreter-version variance.
3. **Rust toolchain missing locally:** `cargo test` and `maturin develop` must be run on a Rust-enabled machine or CI runner.
