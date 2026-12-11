# Day 6 – Locust Load Testing Guide

This guide explains how to run safe, bounded Locust load tests against the TachyonPulse FastAPI workload simulator (`simulator/main.py`) using `simulator/locustfile.py`.

## 1. Install Dependencies

From the repository root (`D:\infotact-tachyonpulse`):

```powershell
pip install -r requirements.txt
```

This installs `fastapi`, `uvicorn[standard]`, and `locust`.

## 2. Start the Simulator Server

Start the FastAPI simulator in a terminal:

```powershell
python -m uvicorn simulator.main:app --host 127.0.0.1 --port 8000
```

*(If port `8000` is already in use locally, substitute another port such as `--port 18000` and match it in `--host` below.)*

## 3. Run Locust

### Headless Smoke Load Test (Recommended for Quick Verification)

Run 2 concurrent users with a spawn rate of 1 user/second for 10 seconds:

```powershell
python -m locust -f simulator/locustfile.py --headless -u 2 -r 1 -t 10s --host http://127.0.0.1:8000
```

### Interactive Web UI

Start Locust with the web UI and open `http://127.0.0.1:8089`:

```powershell
python -m locust -f simulator/locustfile.py --host http://127.0.0.1:8000
```

## 4. Endpoints Covered & Safety Bounds

`simulator/locustfile.py` uses `SimulatorUser` with `between(1.0, 3.0)` wait times and bounded payloads to avoid overloading the local machine:

| Endpoint | Weight | Payload / Behavior | Expected Status |
| --- | --- | --- | --- |
| `GET /health` | 4 | Liveness check | `200` |
| `POST /stress/cpu` | 2 | `{"duration_seconds": 0.15}` | `200` |
| `POST /stress/memory` | 2 | `{"size_mb": 4, "retention_seconds": 0.15}` | `200` |
| `POST /stress/block` | 2 | Fixed 50ms intentional blocker | `200` |
| `POST /stress/timeout` | 1 | `{"timeout_seconds": 0.05, "operation_seconds": 0.15}` | `504` |

## 5. Interpreting the Results

- **Request Counts & Failures:** Expect `0` failures under small user counts (`-u 2`). Note that `POST /stress/timeout` validates HTTP `504` + `status: "timed_out"` + `task_cancelled: true` as a **success** via `catch_response=True`.
- **Response Times (ms):**
  - `GET /health` should stay low-latency (typically `< 10ms` when not blocked by `/stress/block`).
  - `POST /stress/block` will average `>= 50ms` because of the intentional synchronous `time.sleep(0.05)`.
  - `POST /stress/cpu` and `POST /stress/memory` will average `~150ms+` matching their `0.15s` configured durations.
  - `POST /stress/timeout` will average `~50ms` matching its `0.05s` timeout threshold.
- **Concurrency Limits:** `/stress/cpu` and `/stress/memory` enforce a max concurrency of `2` in the simulator (`HTTP 429` if exceeded). Keep user counts small (`2–3` users) unless you intentionally want to observe `429` rate limiting.
