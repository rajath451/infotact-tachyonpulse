# TachyonPulse – Final Live Demo Script & Rehearsal Checklist (Week 4, Day 7)

**Date:** January 1, 2027  
**Branch:** `rajath`  
**Target Flow (Acceptance Gate 2):**  
`Start Simulator -> Attach PID -> Trigger 50ms Blocker -> Trigger Health-Check Hang -> Export Standalone HTML Report`

---

## 1. Pre-Demo Setup (2 Minutes Before Recording)

1. Ensure clean terminals in `D:\infotact-tachyonpulse`:
   - **Terminal 1 (Target FastAPI Simulator on Python 3.15):**
     ```powershell
     py -3.15 -m uvicorn simulator.main:app --host 127.0.0.1 --port 8000 --log-level warning
     ```
   - **Terminal 2 (React APM Dashboard):**
     ```powershell
     cd dashboard
     npm run dev -- --host 127.0.0.1 --port 5173
     ```
   - **Browser:** Open `http://127.0.0.1:5173` and verify header pill shows `Live WS (connected)`.
2. Verify `/health` responds `200 OK`:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/health
   ```

---

## 2. Live Demo Walkthrough (3–4 Minutes)

### Step 1 — Architecture & Live Flame Stream (`0:00 – 0:45`)
- Show the TachyonPulse APM dashboard connected to `ws://127.0.0.1:8000/ws/profile`.
- Point out the live `status` and 2-second `stack_update` cadence, plus the **Async Coroutine Stacks** vs **OS Thread Stacks** tabs and **SearchBar** frame filter.

### Step 2 — External Zero-Edit PID Attachment (`0:45 – 1:30`)
- Find the Uvicorn worker PID and attach Member 1's Python 3.15 PID sampler (`sampler/attacher.py`) without modifying `simulator/main.py`:
  ```powershell
  py -3.15 -m sampler.cli --pid <UVICORN_PID> --freq 1000 --mode wall --duration 15
  ```
- Show that normal `/health` traffic stays responsive (`< 2%` throughput overhead per `docs/final_benchmarks.md`).

### Step 3 — Trigger 50ms Event-Loop Blocker & Alert (`1:30 – 2:15`)
- Trigger the intentional 50ms synchronous blocker inside an `async def` route:
  ```powershell
  Invoke-RestMethod -Method Post http://127.0.0.1:8000/stress/block
  ```
- Point out the **LiveAlerts** panel displaying the `blocker_alert` (`severity: critical`, `duration_ms >= 50ms`, culprit frame) and clicking the alert to highlight the matching frame in the flame graph.

### Step 4 — Commit A vs. Commit B Regression Diffing (`2:15 – 2:50`)
- Enable **Diff Mode** (`DiffToggle`) and capture baseline while running:
  ```powershell
  Invoke-RestMethod -Method Post http://127.0.0.1:8000/regression/cpu -ContentType "application/json" -Body '{"commit":"baseline","iterations":200}'
  ```
- Trigger Commit B regression:
  ```powershell
  Invoke-RestMethod -Method Post http://127.0.0.1:8000/regression/cpu -ContentType "application/json" -Body '{"commit":"regression","iterations":200,"regression_multiplier":4}'
  ```
- Highlight `+%` regression delta in the diff view.

### Step 5 — Trigger Health-Check Hang & Hang-Dump Viewer (`2:50 – 3:30`)
- Trigger the controllable hang route (`FR-09`):
  ```powershell
  Invoke-RestMethod "http://127.0.0.1:8000/health?hang=true&hang_seconds=2.5"
  ```
- Show `sampler/health_monitor.py` / `HangSnapshotDumper` emitting the `hang_dump` event and inspect the formatted coroutine & OS thread tracebacks in **HangViewer**.

### Step 6 — Standalone HTML Report Export (`3:30 – 4:00`)
- Click **Export HTML** (`dashboard/src/utils/exportHtml.js`) to download the self-contained HTML report.
- Open the downloaded `.html` file offline in a browser tab to confirm the flame graph, alerts, and hang dump render cleanly with zero backend dependency.

---

## 3. Backup Recording & Contingency Plan

- **Live-network / WebSocket glitch fallback:**
  - Switch the dashboard to Mock mode (`Switch to Mock` button / `ws://127.0.0.1:8000/ws/stream?mode=mock`) or run `node dashboard/mock-ws-server.js` (which includes `hang_dump` and `blocker_alert` fixtures).
- **Backup screen recording:**
  - Record a full 1080p local MP4 pass of Steps 1–6 using Windows Game Bar (`Win + Alt + R`) or OBS before the Final Review window (Jan 5–10, 2027) so an offline clip is ready if live screen-sharing lags.
