# TachyonPulse – Baseline Benchmark Results (Unprofiled)

**Date:** December 14, 2026  
**Branch:** `rajath`  
**Profiler:** None (baseline)

## 1. Reproducible Configuration

- **Runner:** `simulator/benchmark.py`
- **Target app:** `uvicorn simulator.main:app --host 127.0.0.1 --port 18002`
- **Locust file:** `simulator/locustfile.py` (`SimulatorUser`, `wait_time = between(1.0, 3.0)`)
- **Concurrency:** `2` users (`-u 2`), spawn rate `1` user/s (`-r 1`)
- **Warm-up:** `5` seconds (`--warmup 5`)
- **Measured duration:** `60` seconds (`--duration 60`)

Exact command:

```powershell
python -m simulator.benchmark --port 18002 --users 2 --spawn-rate 1 --warmup 5 --duration 60
```

## 2. Machine Details

- **OS:** `Windows-11-10.0.26300-SP0`
- **Python:** `3.14.0`
- **Logical CPUs:** `12`
- **Total RAM:** `15.35 GB`

## 3. Aggregated Baseline Results (60s)

| Metric | Value |
| --- | --- |
| Total Requests | `54` |
| Failures | `0` (`0.00%`) |
| Throughput (RPS) | `0.95` req/s |
| Average Latency | `94.76` ms |
| Median (p50) Latency | `56.0` ms |
| p95 Latency | `210.0` ms |
| p99 Latency | `225.0` ms |
| Max Latency | `225.82` ms |
| Server Avg CPU | `3.69%` (max `40.6%`) |
| Server Avg RSS Memory | `56.92 MB` (max `60.91 MB`) |

## 4. Per-Endpoint Request Distribution

| Method | Endpoint | Requests | Failures | RPS | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET` | `GET /health` | 18 | 0 | 0.32 | 5.52 | 4.0 | 23.0 | 23.0 | 23.39 |
| `POST` | `POST /stress/block` | 5 | 0 | 0.09 | 54.70 | 55.0 | 54.0 | 54.0 | 55.00 |
| `POST` | `POST /stress/cpu` | 10 | 0 | 0.18 | 156.34 | 160.0 | 160.0 | 160.0 | 163.61 |
| `POST` | `POST /stress/memory` | 13 | 0 | 0.23 | 210.42 | 210.0 | 225.0 | 225.0 | 225.82 |
| `POST` | `POST /stress/timeout` | 8 | 0 | 0.14 | 55.70 | 56.0 | 57.0 | 57.0 | 57.30 |
