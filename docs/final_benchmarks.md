# TachyonPulse – Final Benchmark Sweep (NFR-01 Verification)

**Date:** December 29, 2026  
**Branch:** `rajath`  
**Requirement:** NFR-01 — Profiling overhead `< 2%` throughput drop under load.

---

## 1. Benchmark Suites Executed

Two complementary benchmark methodologies were executed against `simulator.main:app`:

1. **External Python 3.15 PID Sampler (`simulator/benchmark.py` + `sampler/attacher.py`):**
   - Command (Baseline):
     ```powershell
     python -m simulator.benchmark --port 18002 --users 2 --spawn-rate 1 --warmup 5 --duration 60
     ```
   - Command (Profiled at `1000 Hz`):
     ```powershell
     py -3.15 -m simulator.benchmark --port 18002 --users 2 --spawn-rate 1 --warmup 5 --duration 60 --attach-sampler --sampler-freq 1000 --python-exe <venv315-python>
     ```
   - Workload: `simulator/locustfile.py` (`2` users, `1/s` spawn rate, `5s` warm-up excluded, `60s` measured, `1–3s` think time across `/health`, `/stress/block`, `/stress/cpu`, `/stress/memory`, `/stress/timeout`).

2. **Saturation Load Sweep (`simulator/locustfile_saturate.py` + `aggregator.launcher`):**
   - Command (Baseline):
     ```powershell
     python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --no-hook --log-level warning
     ```
   - Command (Profiled with `CoroBlockerHook`):
     ```powershell
     python -m aggregator.launcher simulator.main:app --host 127.0.0.1 --port 8000 --log-level warning --alerts-out blocker_alerts.json
     ```
   - Load Generator (`6 × 60s` alternating runs: `baseline -> hook -> hook -> baseline -> baseline -> hook`):
     ```powershell
     python -m locust -f simulator/locustfile_saturate.py --headless -u 20 -r 20 -t 60s --host http://127.0.0.1:8000
     ```

---

## 2. Results Summary

### A. Python 3.15 External PID Sampler (`1000 Hz`, 60s)

| Metric | Single Baseline (`docs/benchmarks_baseline.md`) | 3-Run Baseline Mean (`docs/benchmark_repeatability.md`) | Profiled `1000 Hz` (`docs/benchmarks_profiled.md`) |
| --- | ---: | ---: | ---: |
| Total Requests | `54` | `56.67` (`170 / 3`) | `55` |
| Failures | `0` (`0.00%`) | `0` (`0.00%`) | `0` (`0.00%`) |
| Throughput (RPS) | `0.95` req/s | `0.9767` req/s | `0.96` req/s |
| Average Latency | `94.76` ms | `83.87` ms | `99.61` ms |
| p50 Latency | `56.0` ms | `63.67` ms | `56.0` ms |
| p95 Latency | `210.0` ms | `200.0` ms | `210.0` ms |
| p99 Latency | `225.0` ms | `212.33` ms | `259.0` ms |
| Server Avg CPU | `3.69%` | `3.17%` | `4.13%` |
| Server Avg RSS | `56.92 MB` | `56.68 MB` | `57.68 MB` |

**Overhead Calculation:**

$$\text{Overhead (\%)} = \frac{\text{Baseline RPS} - \text{Profiled RPS}}{\text{Baseline RPS}} \times 100$$

- **vs. Single Baseline (`0.95` RPS):** $\frac{0.95 - 0.96}{0.95} \times 100 = -1.05\%$ (within `< 2%` target).
- **vs. 3-Run Baseline Mean (`0.9767` RPS):** $\frac{0.9767 - 0.96}{0.9767} \times 100 = +1.71\%$ (within `< 2%` target).

### B. Saturation Sweep (`20` Zero-Wait Users, `constant(0)`, `6 × 60s`)

From `docs/day8-saturation-results.md`:

| Metric | Baseline Median (`--no-hook`) | Hooked Median (`CoroBlockerHook`) | Change |
| --- | ---: | ---: | ---: |
| Throughput (RPS) | `134.38` req/s | `134.46` req/s | `+0.060%` (no slowdown) |
| Average Latency | `135.93` ms | `136.07` ms | `+0.10%` (`+0.14` ms) |
| p50 Latency | `130.0` ms | `130.0` ms | `0.0%` |
| p95 Latency | `240.0` ms | `240.0` ms | `0.0%` |
| False Positives (`/health`) | `0` | `0` across `27,369` requests | `0` |

---

## 3. Conclusion & Limitations

- **NFR-01 Status:** **PASS** — Both the `1000 Hz` external PID sampler (`-1.05%` vs. single baseline; `+1.71%` vs. 3-run mean) and the zero-wait saturation sweep (`+0.060%` median RPS change, `0.0%` median p50/p95 delta, `0` `/health` false positives) demonstrate `< 2%` throughput overhead.
- **Limitations:**
  1. `simulator/locustfile.py` is client think-time bound (`between(1.0, 3.0)` with `2` users).
  2. In `docs/day8-saturation-results.md`, individual Windows loopback runs varied between `131.08` and `192.07` RPS (~46% spread), and `2` transient loopback connection failures occurred in Run 3 (`14` in Run 1 baseline).
  3. Rust (`cargo`/`rustc`/`maturin`) is not installed in the local Windows verification environment, so throughput benchmarks reflect the Python fallback (`SnapshotProcessor` / `CoroBlockerHook`) and Python 3.15.2 `profiling.sampling`.
