# TachyonPulse Dashboard (Track B)

A React + Vite telemetry dashboard for visualizing Python `async` coroutine await-chains, OS thread stacks, and event-loop blocker alerts in real time or from static capture snapshots.

## Features

- **Async & Thread Flamegraphs (`ViewTabs`, `AsyncFlame`, `FlameGraph`)**: Interactive `d3-flame-graph` visualization with separate **Async Coroutine Stacks** and **OS Thread Stacks** tabs, per-view color palettes, mode filtering (`all`, `cpu`, `wall`, `gil`, `exception`), search filtering, hover/click inspection, and zoom reset.
- **Event-Loop Blocker Alerts (`AlertPanel`)**: Displays severity-coded (`critical` / `warning`) blocker alerts with coroutine name, culprit frame, duration vs. threshold overrun (`+ms`), timestamp, and expandable stack traces.
- **Alert-to-Frame Highlighting (`frameMatcher.js`)**: Clicking any alert card highlights the matching culprit frame(s) directly inside the rendered D3 flamegraph, shows a clear highlight badge, and provides a one-click reset.
- **Mock & Live Telemetry (`useTelemetry.js`, `telemetrySchema.js`)**:
  - Defaults to static snapshot fixtures (`src/mocks/week2_capture.json` with fallback to `src/mocks/flameData.json`).
  - Toggle to **Live** mode to stream `stack_update`, `blocker_alert`, and `status` events over WebSocket (`VITE_WS_URL`, defaulting to `ws://127.0.0.1:8000/ws/stream`).
  - Validates and normalizes `metadata.pid`/`pid`, `stack_aggregates`/`aggregates`, `alerts`/`blocker_alerts`, and sample count fields (`sample_count`, `count`, `samples`, `value`) before rendering.
- **Resilient Rendering (`ErrorBoundary.jsx`)**: Wraps the alert panel and flamegraph panel individually so unexpected rendering errors fail gracefully with a **Retry Render** control instead of blanking the dashboard.

## Project Structure

```text
dashboard/
├── src/
│   ├── components/
│   │   ├── AlertPanel.jsx       # Blocker alert list, severity badges & stack viewer
│   │   ├── AsyncFlame.jsx       # View-scoped wrapper around FlameGraph
│   │   ├── ErrorBoundary.jsx    # Isolated error recovery for UI panels
│   │   ├── FlameControls.jsx    # Mode filter, search, mock/live toggle & reset zoom
│   │   ├── FlameGraph.jsx       # d3-flame-graph rendering & alert highlighting
│   │   ├── Header.jsx           # Active PID, mode, source & connection status
│   │   └── ViewTabs.jsx         # Async vs. OS Thread view switcher with counts
│   ├── hooks/
│   │   └── useTelemetry.js      # Mock snapshot + WebSocket telemetry hook
│   ├── mocks/
│   │   ├── flameData.json       # Base mock fixture
│   │   └── week2_capture.json   # Week 2 static snapshot schema baseline
│   ├── utils/
│   │   ├── flameTree.js         # Converts stack aggregates into D3 tree format
│   │   ├── frameMatcher.js      # Alert-to-frame highlighting utility
│   │   └── telemetrySchema.js   # Payload validation and normalization
│   └── App.jsx
└── package.json