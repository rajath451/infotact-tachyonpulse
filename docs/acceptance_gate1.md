# TachyonPulse – Acceptance Gate 1 Verification Report

**Date:** December 15, 2026  
**Branch:** `rajath`  
**Status:** **PASS**

## 1. Objective

Verify that Track A's event-loop blocker detection (`CoroBlockerHook` + `ProfilerSession` + `TelemetryStreamer`) detects the exact 50ms blocking coroutine (`POST /stress/block` → `blockers.py:trigger_event_loop_blocker:81`) under load without modifying the target application source code, and emits schema-valid JSON messages over `WS /ws/stream`.

## 2. Reproducible Execution Instructions

From `D:\infotact-tachyonpulse`:

```powershell
python -m simulator.verify_gate1 --port 18004 --block-requests 5 --listen-seconds 8
```

What `simulator/verify_gate1.py` does:
1. Starts the unmodified `uvicorn simulator.main:app --host 127.0.0.1 --port 18004` server.
2. Connects a WebSocket client to `ws://127.0.0.1:18004/ws/stream` (activating `LiveTelemetryBridge` → `ProfilerSession` → `CoroBlockerHook`).
3. Sends `5` `GET /health` + `5` `POST /stress/block` requests.
4. Validates every received WebSocket message against `docs/schema.json` using `jsonschema.Draft202012Validator`.
5. Confirms at least one `blocker_alert` attributes `blockers.py:trigger_event_loop_blocker` with `duration_ms >= 45.0`.

## 3. Observed Execution Summary

- **Exit Code:** `0` (`PASS`)
- **`POST /stress/block` requests sent:** `5` (all `200 OK`)
- **`GET /health` requests sent:** `5` (all `200 OK`)
- **Total WebSocket messages validated against `docs/schema.json`:** `12`
  - `stack_update`: `10`
  - `blocker_alert`: `1` (`matching_50ms_blocker_alerts: 1`)
  - `status`: `1`

## 4. Actual Captured JSON Evidence

### Captured `blocker_alert` (from `WS /ws/stream`)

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

### Captured `stack_update` (from `WS /ws/stream`)

```json
{
  "event": "stack_update",
  "timestamp": "2026-12-15T15:00:48.096736Z",
  "data": {
    "type": "stack_aggregate",
    "timestamp": "2026-12-15T15:00:48.096736Z",
    "pid": 18724,
    "mode": "wall",
    "stack": "main.py:_run_loop:82;tasks.py:wait_for:488;locks.py:wait:213",
    "sample_count": 1,
    "percentage": 10.0
  }
}
```

### Sample `POST /stress/block` HTTP Response

```json
{
  "status": "completed",
  "workload_type": "event_loop_blocker",
  "pid": 18724,
  "configured_blocking_ms": 50.0,
  "measured_duration_ms": 50.51,
  "message": "Intentional 50ms synchronous event-loop blocker completed (measured 50.51ms; local testing only)."
}
```
