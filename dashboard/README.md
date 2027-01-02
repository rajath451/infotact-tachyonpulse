# TachyonPulse Dashboard (Track B · Member 4)

A React + Vite telemetry dashboard for visualizing Python `async` coroutine await-chains, OS thread stacks, event-loop blocker alerts, hung-process snapshot dumps, standalone offline HTML reports, and differential flamegraph regressions in real time or from static capture snapshots.

## Features

- **Async & Thread Flamegraphs (`ViewTabs`, `AsyncFlame`, `FlameGraph`)**: Interactive `d3-flame-graph` visualization with separate **Async Coroutine Stacks** and **OS Thread Stacks** tabs, per-view color palettes, mode filtering (`all`, `cpu`, `wall`, `gil`, `exception`), search filtering (`SearchBar.jsx`), hover/click inspection, and zoom reset. Configured with an inverted icicle layout (`.inverted(true)`) and a scrollable viewport to prevent vertical headroom artifacts from deep live stacks.
- **Event-Loop Blocker Alerts & Live Sync (`AlertPanel`, `LiveAlerts`)**: Displays severity-coded (`critical` / `warning`) blocker alerts with coroutine name, culprit frame, duration vs. threshold overrun (`+ms`), timestamp, expandable stack traces, and segmented severity pills. `LiveAlerts` synchronizes alerts with the live WebSocket stream, deduplicates repeat bursts, and guards highlight selection against capped buffers.
- **Hung-Dump Viewer (`HangViewer.jsx`)**: Schema-aligned inspector for `hang_dump` events (`async_tasks` and `threads`) with tab switching, filtering, and expandable coroutine/thread tracebacks.
- **Standalone Offline HTML Report (`exportHtml.js`, `src/styles/export.css`)**: Exports a self-contained `.html` report bundling the current flamegraph SVG, alerts, and hang dumps using `?raw` CSS embedding, `<style>` tag escaping, and `@media print` rules.
- **Alert-to-Frame Highlighting (`frameMatcher.js`)**: Clicking any alert card highlights the matching culprit frame(s) directly inside the rendered D3 flamegraph, shows a clear highlight badge, and provides a one-click reset.
- **Differential View (`DiffToggle`)**: Captures a baseline snapshot and computes frame-by-frame delta percentages to highlight color-coded `+%` regressions and `-%` improvements, keyed by `view_type | mode | stack`, with click-to-filter support.
- **Mock & Live Telemetry (`useTelemetry.js`, `useWebSocket.js`, `telemetrySchema.js`, `flameStore.jsx`)**:
  - Defaults to static snapshot fixtures (`src/mocks/week2_capture.json` with fallback to `src/mocks/flameData.json`).
  - Toggle to **Live** mode to stream `status`, `stack_update` (`stack_aggregate`), `blocker_alert`, and `hang_dump` events over WebSocket (`VITE_WS_PROFILE_URL`, defaulting to `ws://127.0.0.1:8000/ws/profile`, with `useWebSocket.js` handling exponential backoff reconnection, jitter, and manual connect/disconnect controls).
  - Unwraps backend `{ event, data, timestamp }` envelopes and normalizes `metadata.pid`/`pid`, `stack_aggregates`/`aggregates`, `alerts`/`blocker_alerts`, and weight fields (`sample_count`, `count`, `samples`, `percentage`, `value`) before rendering.
- **Redraw Stabilization (`src/styles/flame.css`)**: Uses GPU-composited transitions, layout containment (`contain: layout style`), `overflow-anchor: none`, and `prefers-reduced-motion` support to minimize flicker during live redraws.
- **Resilient Rendering (`ErrorBoundary.jsx`)**: Wraps the live stream, alert panel, flamegraph panel, and hang viewer individually so unexpected rendering errors fail gracefully with a recovery control instead of blanking the dashboard.

## Local Development

From the `dashboard` directory:

```powershell
# Install dependencies
npm install

# Start Vite dev server
npm run dev

# Run strict zero-warning lint check and production build
npx eslint . --max-warnings 0; if ($LASTEXITCODE -eq 0) { npm run build }
```

## Directory Structure

```text
dashboard/
├── scripts/
│   └── mock-ws-server.mjs       # Local WebSocket telemetry emitter
├── src/
│   ├── components/
│   │   ├── AlertPanel.jsx       # Blocker alert list, severity badges & stack viewer
│   │   ├── AsyncFlame.jsx       # View-scoped wrapper around FlameGraph
│   │   ├── ConnectionBadge.jsx  # WebSocket connection status indicator
│   │   ├── DiffToggle.jsx       # Baseline capture & +% / -% diff view
│   │   ├── ErrorBoundary.jsx    # Isolated error recovery for UI panels
│   │   ├── FlameControls.jsx    # Mode filter, search, mock/live toggle & reset zoom
│   │   ├── FlameGraph.jsx       # d3-flame-graph inverted icicle renderer & highlighting
│   │   ├── HangViewer.jsx       # Hung-process coroutine & thread traceback viewer
│   │   ├── Header.jsx           # Active PID, mode, source & connection status
│   │   ├── LiveAlerts.jsx       # Live alert sync & severity filters around AlertPanel
│   │   ├── LiveFlame.jsx        # Live WebSocket stream monitor
│   │   ├── SearchBar.jsx        # Function/module search & match navigation
│   │   └── ViewTabs.jsx         # Async vs. OS Thread view switcher with counts
│   ├── hooks/
│   │   ├── useTelemetry.js      # Mock snapshot telemetry loader
│   │   └── useWebSocket.js      # Live WS client, envelope normalization & hang routing
│   ├── mocks/
│   │   ├── flameData.json       # Base mock fixture
│   │   └── week2_capture.json   # Week 2 static snapshot schema baseline
│   ├── state/
│   │   ├── flameStore.jsx       # FlameStoreProvider state, dedupe & hang_dump reducer
│   │   └── flameStoreContext.js # Shared context hooks
│   ├── styles/
│   │   ├── export.css           # Standalone HTML report & @media print styles
│   │   └── flame.css            # Redraw stabilization, hover guards & alert sync polish
│   ├── utils/
│   │   ├── exportHtml.js        # Standalone offline HTML report generator
│   │   ├── flameTree.js         # Converts stack aggregates into D3 tree format
│   │   ├── frameMatcher.js      # Alert-to-frame highlighting utility
│   │   └── telemetrySchema.js   # Payload validation and normalization
│   └── App.jsx
└── package.json
```

## Screenshots

- Live dashboard & severity filters: `../docs/screenshots/dashboard_live.png`
- Hung-Dump Viewer (`async_tasks` & `threads`): `../docs/screenshots/hang_viewer.png`
- Exported HTML report print preview: `../docs/screenshots/report-print-preview.png`