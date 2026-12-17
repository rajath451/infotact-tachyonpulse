# Day 7 – Week 1 Integration & Verification Summary

**Date:** December 11, 2026  
**Branch:** `rajath` (synced with `origin/main` at `783a290`)

## 1. Merged Branches Verified on `main`

All four Week 1 track branches are merged into `origin/main`:

| PR | Branch | Summary |
| --- | --- | --- |
| #1 | `rajath` | FastAPI workload simulator (`/health`, `/stress/*`, `/ws/stream`), shared schema (`docs/schema.json`), Locust load tests (`simulator/locustfile.py`) |
| #2 | `sanskruti` | Rust/PyO3 aggregator (`aggregator/`), async profiler, blocker detector/hook, hang snapshot dumper, and schema-validated integration tests |
| #3 | `Anmol-Singh` | Vite + React + `d3-flame-graph` dashboard (`frontend/`) wired to `ws://127.0.0.1:8000/ws/stream` |
| #4 | `Aditi` | Python 3.15 PID attacher, CLI (`--mode`, `--all-threads`), permissions, and schema-aligned `folded_stack` formatter |

## 2. Integrated Verification Results (Post-Merge)

- **`python -m pytest tests -v`:** `37 passed, 4 skipped, 1 failed` in `35.14s`
  - All 17 simulator tests (`test_simulator_health.py`, `test_simulator_stress.py`, `test_simulator_blockers.py`, `test_simulator_ws.py`) passed.
  - 20 aggregator/blocker/streamer/hang-snapshot tests passed.
  - 4 Rust PyO3 extension tests skipped (`cargo`/`maturin` not installed in this environment).
  - 1 timing-sensitive benchmark (`test_end_to_end_integration.py::test_overhead_benchmark_meets_nfr01_budget`) exceeded its wall-clock overhead threshold under local load.
- **`python -m unittest discover -s sampler/tests -v`:** `13 tests ran — OK` (`1` Linux-only permission test skipped on Windows).
- **Frontend (`frontend/`):** `npm ci`, `npm run build` (`vite build`), and `npm run lint` (`eslint .`) passed on `Anmol-Singh` (`fecdc9f`).
- **Rust (`aggregator/`):** `cargo test` and `maturin` build are pending verification in an environment with Rust + `maturin` installed.
