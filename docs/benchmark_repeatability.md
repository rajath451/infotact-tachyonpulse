# TachyonPulse – Baseline Benchmark Repeatability Report

**Date:** December 16, 2026  
**Branch:** `rajath`  
**Command (identical for all 3 runs):**
```powershell
python -m simulator.benchmark --port 18002 --users 2 --spawn-rate 1 --warmup 5 --duration 60
```

## 1. Benchmark Audit Summary (`simulator/benchmark.py` & `simulator/locustfile.py`)

- **Warm-up exclusion:** Confirmed. Warm-up (`5s`) runs in a separate `_run_locust_phase(..., csv_prefix=None)` subprocess *before* the measured 60s `locust_proc` (`--csv`), so warm-up requests are excluded from measured metrics.
- **Why baseline RPS is ~0.95–0.98 req/s:**
  - `SimulatorUser` uses `wait_time = between(1.0, 3.0)` (mean think time = `2.0s` per request) with `users = 2`.
  - Weighted mean endpoint latency is `~0.08–0.10s`.
  - By Little's Law ($\text{RPS} \approx \frac{N}{E[S] + E[W]} = \frac{2}{0.10 + 2.00} \approx 0.95\text{ req/s}$), throughput is **client think-time bound**, not server CPU saturated (`~3%` avg CPU).
- **Measurement notes:** `psutil.Process.cpu_percent(interval=None)` is sampled every `0.5s` on the resolved `uvicorn` worker PID (`_resolve_worker_pid`); `spawn_rate=1` with `users=2` means the 2nd user ramps in 1s into the 60s window.

## 2. Three Identical 60-Second Baseline Runs (No Profiler)

| Run | Server PID | Requests | Failures | RPS | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Avg CPU (%) | Max CPU (%) | Avg RSS (MB) | Max RSS (MB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Run 1 | 15040 | 57 | 0 | 0.98 | 84.98 | 64.0 | 200.0 | 200.0 | 204.03 | 2.92 | 37.5 | 56.79 | 60.74 |
| Run 2 | 21320 | 57 | 0 | 0.98 | 77.69 | 63.0 | 200.0 | 220.0 | 224.55 | 3.05 | 31.2 | 56.93 | 60.91 |
| Run 3 | 18140 | 56 | 0 | 0.97 | 88.93 | 64.0 | 200.0 | 217.0 | 217.77 | 3.53 | 34.4 | 56.32 | 56.34 |

## 3. Repeatability Statistics

- **Average RPS:** `0.9767` req/s
- **Standard Deviation:** `0.0058` req/s (`CV = 0.59%`)
- **Min / Max RPS:** `0.97` / `0.98` req/s (spread `0.01` req/s, `1.02%`)
- **p99 Latency Range:** `200.0` – `220.0` ms (mean `212.33` ms)
- **Failures:** `0` across all `170` total requests (`0.00%`)
