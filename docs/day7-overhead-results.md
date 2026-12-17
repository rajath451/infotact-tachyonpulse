# Day 7 — Live FastAPI + Locust Overhead & Blocker Detection Results

**Date Executed:** 2026-12-17  
**Target Server (Unmodified):** `simulator.main:app` launched via `aggregator.launcher`  
**Load Generator:** `locust -f simulator/locustfile.py --headless -u 20 -r 5 -t 60s --exit-code-on-error 0`  
**Schedule Order:** `baseline -> hook -> hook -> baseline -> baseline -> hook` (`6` alternating 60-second runs)

---

## 1. Exact Run Commands

- **Baseline (`--no-hook`):**
  ```powershell
  python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --no-hook
  ```
- **Profiled (`CoroBlockerHook` enabled):**
  ```powershell
  python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --alerts-out blocker_alerts.json
  ```
- **Locust Load:**
  ```powershell
  python -m locust -f simulator/locustfile.py --headless -u 20 -r 5 -t 60s --host http://127.0.0.1:8000
  ```

---

## 2. Per-Run Throughput & Latency Table (`6 × 60s`)

| Run | Mode | Requests | Failures* | RPS (`req/s`) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | `/stress/block` Avg (ms) | Alerts Captured |
| :-: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | `baseline` (`--no-hook`) | 556 | 2 | **9.30** | 98.63 | 71.0 | 220.0 | 280.0 | 70.57 | 0 |
| 2 | `hook` (CoroBlockerHook) | 557 | 7 | **9.34** | 106.07 | 78.0 | 240.0 | 300.0 | 75.39 | 176 |
| 3 | `hook` (CoroBlockerHook) | 571 | 7 | **9.58** | 100.80 | 78.0 | 230.0 | 250.0 | 73.59 | 152 |
| 4 | `baseline` (`--no-hook`) | 555 | 7 | **9.30** | 105.50 | 74.0 | 230.0 | 310.0 | 74.09 | 0 |
| 5 | `baseline` (`--no-hook`) | 565 | 7 | **9.47** | 99.06 | 74.0 | 220.0 | 260.0 | 68.18 | 0 |
| 6 | `hook` (CoroBlockerHook) | 560 | 4 | **9.37** | 98.66 | 73.0 | 220.0 | 260.0 | 75.23 | 170 |

*\*Note on Failures:* All 2–7 failures per run were expected HTTP `429` responses from `POST /stress/cpu` (`MAX_CONCURRENT_CPU_REQUESTS = 2` concurrency guard inside `simulator/routes/stress.py`) under 20 concurrent users.

---

## 3. Median Summary (NFR-01 Evaluation)

- **Median Baseline RPS** (`[9.30, 9.30, 9.47]`): **`9.30 RPS`**
- **Median Hooked RPS** (`[9.34, 9.58, 9.37]`): **`9.37 RPS`**
- **Median Throughput Change:** **`-0.753%`** drop (hooked median within pacing variance and below the **`< 2.0%` NFR-01** overhead target)
- **Median Response Time (`p50` / `p95` / `p99`):**
  - Baseline medians: `p50 = 74.0 ms`, `p95 = 220.0 ms`, `p99 = 280.0 ms`
  - Hooked medians: `p50 = 78.0 ms`, `p95 = 230.0 ms`, `p99 = 260.0 ms`

> **Methodology Note:** `simulator/locustfile.py` uses `wait_time = between(1.0, 3.0)` per user, so 20 concurrent users are pacing-limited at `~9.3–9.6 RPS` rather than CPU-saturated. The paired synthetic micro-benchmark in `tests/test_end_to_end_integration.py` (`OverheadBenchmark`) separately verifies intrinsic loop overhead (`<= 2.0%` median).

---

## 4. Zero-Edit Blocker Pinpointing Proof (`POST /stress/block`)

Without modifying any line in `simulator/main.py` or `simulator/routes/blockers.py`, `aggregator.launcher` captured `152–176` `docs/schema.json`-valid alerts per 60-second run, including exact `critical` attribution for the intentional `50ms` blocker route:

```json
{
  "type": "blocker_alert",
  "timestamp": "2026-12-17T15:45:36.905911Z",
  "pid": 19348,
  "duration_ms": 50.312,
  "threshold_ms": 20.0,
  "coroutine": "blockers.py:trigger_event_loop_blocker:81",
  "message": "Event loop blocked for 50.31ms (threshold 20.00ms) in blockers.py:trigger_event_loop_blocker:81",
  "severity": "critical"
}
```
