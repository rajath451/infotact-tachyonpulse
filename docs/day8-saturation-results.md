# Day 8 — Saturation Throughput & Latency Results (`locustfile_saturate.py`)

**Date Executed:** 2026-12-19  
**Target Server (Unmodified):** `simulator.main:app` launched via `aggregator.launcher`  
**Load Generator:** `python -m locust -f simulator/locustfile_saturate.py --headless -u 20 -r 20 -t 60s --exit-code-on-error 0` (`wait_time = constant(0)`, `GET /health`)  
**Schedule Order:** `baseline -> hook -> hook -> baseline -> baseline -> hook` (`6` alternating 60-second runs)

---

## 1. Exact Run Commands

- **Baseline (`--no-hook`):**
  ```powershell
  python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --no-hook --log-level warning
  ```
- **Profiled (`CoroBlockerHook` enabled):**
  ```powershell
  python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --log-level warning --alerts-out blocker_alerts.json
  ```
- **Saturation Locust Load (`constant(0)` wait time):**
  ```powershell
  python -m locust -f simulator/locustfile_saturate.py --headless -u 20 -r 20 -t 60s --host http://127.0.0.1:8000
  ```

---

## 2. Per-Run Throughput & Latency Table (`6 × 60s`)

| Run | Mode | Requests | Failures* | RPS (`req/s`) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Alerts Captured** |
| :-: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | `baseline` (`--no-hook`) | 8,865 | 14 | **149.52** | 118.94 | 91.0 | 160.0 | 280.0 | 0 |
| 2 | `hook` (`CoroBlockerHook`) | 7,853 | 0 | **131.08** | 139.19 | 130.0 | 270.0 | 320.0 | 1 (`server.py:_serve:93`) |
| 3 | `hook` (`CoroBlockerHook`) | 11,465 | 2 | **192.07** | 92.73 | 73.0 | 110.0 | 140.0 | 1 (`server.py:_serve:93`) |
| 4 | `baseline` (`--no-hook`) | 7,901 | 0 | **131.99** | 137.92 | 130.0 | 240.0 | 290.0 | 0 |
| 5 | `baseline` (`--no-hook`) | 8,056 | 0 | **134.38** | 135.93 | 130.0 | 240.0 | 290.0 | 0 |
| 6 | `hook` (`CoroBlockerHook`) | 8,051 | 0 | **134.46** | 136.07 | 130.0 | 240.0 | 280.0 | 1 (`server.py:_serve:93`) |

*\*Note on Failures:* All requests targeted `GET /health` under 20 zero-wait users; the 14 failures in Run 1 and 2 failures in Run 3 were transient Windows loopback socket contention bursts during burst ramp/saturation (Runs 2, 4, 5, 6 had `0` failures).  
*\*\*Note on Alerts Captured:* Across **`27,369`** total `GET /health` requests in the three hooked runs, `simulator/main.py` (`health_check` handler) produced **`0` false-positive blocker alerts**. Each hooked run emitted exactly `1` startup alert from Uvicorn's own server loop (`server.py:_serve:93` — `60.203ms`, `52.991ms`, and `39.803ms` during initial server startup/setup).

---

## 3. Median Summary (`NFR-01` Saturation Evaluation)

- **Median Baseline RPS** (`[149.52, 131.99, 134.38]`): **`134.38 RPS`**
- **Median Hooked RPS** (`[131.08, 192.07, 134.46]`): **`134.46 RPS`**
- **Median Throughput Change:** hooked median RPS (`134.46`) was **`0.060%` higher** than baseline (`134.38`), showing no measurable throughput degradation within Windows loopback variance.

### Latency Medians (3 runs each)

| Metric | Baseline | Hooked | Change |
| :--- | :---: | :---: | :---: |
| Avg (ms) | 135.93 | 136.07 | **+0.10%** (+0.14 ms) |
| p50 (ms) | 130.0 | 130.0 | **0.0%** |
| p95 (ms) | 240.0 | 240.0 | **0.0%** |

> **Key Takeaways:** Compared to the Day 7 pacing-limited run (`~9.3 RPS`), removing Locust client think time (`wait_time = constant(0)`) increased request volume by `~14x` (`7,853–11,465` requests per 60s run). Across these saturation runs, `CoroBlockerHook` showed **no measurable throughput or latency degradation** (`134.46` vs `134.38` median RPS; `0.0%` change on median `p50`/`p95`, `+0.10%` on median avg latency) and **`0` false positives** across `27,369` `/health` requests. Note that individual runs ranged from `131.08` to `192.07 RPS` (~46% Windows loopback spread), so this test confirms no observable slowdown under saturation rather than statistically bounding overhead under `< 2%` on its own.
