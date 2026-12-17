# TachyonPulse – Profiled Benchmark Results (Python 3.15 PID Sampler)

**Date:** December 14, 2026  
**Branch:** `rajath`  
**Profiler:** `sampler/attacher.py` (`python -m profiling.sampling attach -r 1000hz -d 60 --collapsed --mode wall`)

## 1. Reproducible Configuration

- **Runner:** `simulator/benchmark.py`
- **Target app:** `uvicorn simulator.main:app --host 127.0.0.1 --port 18002` (running under Python `3.15.2`)
- **Locust file:** `simulator/locustfile.py` (`SimulatorUser`, `wait_time = between(1.0, 3.0)`)
- **Concurrency:** `2` users (`-u 2`), spawn rate `1` user/s (`-r 1`)
- **Warm-up:** `5` seconds (`--warmup 5`)
- **Measured duration:** `60` seconds (`--duration 60`)
- **Sampler:** Attached at `1000 Hz` for `60s` (`68` unique folded-stack lines captured)

Exact command:

```powershell
py -3.15 -m simulator.benchmark --port 18002 --users 2 --spawn-rate 1 --warmup 5 --duration 60 --attach-sampler --sampler-freq 1000 --python-exe <path-to-venv315-python.exe>
```

## 2. Machine Details

- **OS:** `Windows-11-10.0.26300-SP0`
- **Python (Target & Sampler):** `3.15.2` *(installed side-by-side; `Python 3.14.0` remains default)*
- **Logical CPUs:** `12`
- **Total RAM:** `15.35 GB`

## 3. Baseline vs. Profiled Comparison (60s)

| Metric | Baseline (`docs/benchmarks_baseline.md`) | Profiled (`1000 Hz` Tachyon) | Delta |
| --- | ---: | ---: | ---: |
| Total Requests | `54` | `55` | `+1` |
| Failures | `0` (`0.00%`) | `0` (`0.00%`) | `0` |
| Throughput (RPS) | `0.95` req/s | `0.96` req/s | `+0.01` req/s |
| Average Latency | `94.76` ms | `99.61` ms | `+4.85` ms |
| Median (p50) Latency | `56.0` ms | `56.0` ms | `0.0` ms |
| p95 Latency | `210.0` ms | `210.0` ms | `0.0` ms |
| p99 Latency | `225.0` ms | `259.0` ms | `+34.0` ms |
| Max Latency | `225.82` ms | `259.85` ms | `+34.03` ms |
| Server Avg CPU | `3.69%` (max `40.6%`) | `4.13%` (max `56.1%`) | `+0.44%` pts |
| Server Avg RSS Memory | `56.92 MB` (max `60.91 MB`) | `57.68 MB` (max `61.62 MB`) | `+0.76 MB` (`+1.34%`) |

## 4. Overhead Calculation

Using the required formula:

$$\text{Overhead (\%)} = \frac{\text{Baseline RPS} - \text{Profiled RPS}}{\text{Baseline RPS}} \times 100 = \frac{0.95 - 0.96}{0.95} \times 100 = -1.05\%$$

- **Result:** `-1.05%` RPS overhead (no measurable throughput degradation; well within the `< 2%` NFR-01 overhead target).

## 5. Per-Endpoint Profiled Breakdown

| Method | Endpoint | Requests | Failures | RPS | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET` | `GET /health` | 16 | 0 | 0.28 | 3.99 | 4.0 | 6.0 | 6.0 | 6.45 |
| `POST` | `POST /stress/block` | 8 | 0 | 0.14 | 54.36 | 54.0 | 55.0 | 55.0 | 55.20 |
| `POST` | `POST /stress/cpu` | 12 | 0 | 0.21 | 156.05 | 160.0 | 160.0 | 160.0 | 160.35 |
| `POST` | `POST /stress/memory` | 13 | 0 | 0.23 | 211.42 | 210.0 | 259.0 | 259.0 | 259.85 |
| `POST` | `POST /stress/timeout` | 6 | 0 | 0.10 | 59.78 | 56.0 | 78.0 | 78.0 | 78.20 |

## 6. Limitations

1. **Python version difference:** The baseline run executed on `Python 3.14.0`, while the profiled run executed on `Python 3.15.2` (required for `profiling.sampling`).
2. **Wait-time-bound workload:** `SimulatorUser` uses `between(1.0, 3.0)` think time with `2` concurrent users, so RPS (`~0.95–0.96`) reflects client pacing rather than maximum server saturation.
3. **Windows-specific behavior:** `sampler/permissions.py` skips Linux-only `/proc` permission checks on `win32`, and Windows venv launchers spawn a child `python.exe` process (handled via `_resolve_worker_pid` in `simulator/benchmark.py`).
