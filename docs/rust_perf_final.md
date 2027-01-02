# TachyonPulse — Final Rust vs Python Performance Report (`Member 2 — Track A`)

**Benchmark Environment:** Windows (`win32`), Python `3.15.2`, compiled `tachyonpulse_aggregator` PyO3 release extension (`maturin develop --release`, `opt-level = 3`, `lto = "thin"`, `codegen-units = 1`, `Cargo.lock` locked).  
**Command:** `.\.venv\Scripts\python.exe -m aggregator.python_api --lines 100000 --rounds 5`

---

## 1. 100,000-Line Aggregation & Normalized Tree Diff Benchmark

Synthetic benchmark dataset (`_generate_benchmark_datasets`): `100,000` folded-stack lines across `25` unique stack paths and `4` thread prefixes (`tid:0..3`) with weight shifted on routes `0..4` between baseline (Commit A) and target (Commit B), executed for `5` rounds after warmup:

| Metric (`100,000` lines, `5` rounds, `25` unique stacks) | Observed Result | Notes |
| :--- | :--- | :--- |
| Rust Extension Loaded (`rust_available`) | `true` | Compiled `tachyonpulse_aggregator` (`abi3`) |
| Rust Aggregation Median (`rust_agg_median_ms`) | `352.08 ms` | `284,026.4 lines/sec` throughput |
| Rust Aggregation Best Round (`rust_agg_min_ms`) | `335.997 ms` | Single-pass `parser.rs` + `HashMap` counter |
| Python Aggregation Median (`python_agg_median_ms`) | `1055.246 ms` | `94,764.6 lines/sec` fallback throughput |
| **Rust Speedup (`rust_speedup_x`)** | **`3.0x` faster** | Measured on identical 100k dataset |
| Rust Normalized Diff Median (`rust_diff_median_ms`) | `690.741 ms` | Best round: `651.419 ms` |
| Normalized Regressions / Improvements Detected | `5` regressions, `20` improvements | Peak regression delta: `+3.69%` |

*(Note: Absolute wall-clock timings depend on host CPU thermal/power state during measurement; Rust consistently achieves ~3x aggregation speedup over pure Python on 100k lines.)*

---

## 2. Parity, Correctness & Suite Verification Summary

1. **Rust vs Python Diff Parity (`tests/test_python_api_diff.py`):**
   - `diff_snapshots()` in `aggregator/snapshot_processor.py` uses raw percentage normalization and half-away-from-zero rounding (`_round_two`), matching `diff_engine.rs` with **`0` mismatches** across `200` seeded random uneven-sample trees and fractional drift cases (`33334/66666` vs `33336/66664`).
2. **Rust Crate Unit & Integration Suites (`aggregator/`):**
   - `cargo test --lib`: `1 passed` (`partial_read_recovery_and_bounded_error_capture`)
   - `cargo test --tests`: `16 passed` (`1` lib test + `6` `tests/test_counter.rs` + `9` `tests/test_diff.rs` including `NaN`/`inf` `"N/A"` and `-100..+100` clamp verification)
   - `cargo clippy --tests`: `0` warnings / errors
3. **Python & Dashboard Verification:**
   - Core Member 2 fast suite (`test_rust_extension.py`, `test_python_api_diff.py`, `test_security_guard.py`, `test_blocker_hook.py`, `test_hang_snapshot.py`): `20 passed in 1.55s`
   - Full `pytest tests -v`: `72 passed` | `pytest sampler/tests -v`: `9 passed`
   - Dashboard (`dashboard/`): `npm run lint` (`0` errors) and `npm run build` (`vite build` succeeded)
