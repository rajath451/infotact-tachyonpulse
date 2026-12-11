# TachyonPulse Frontend

Real-time Application Performance Monitoring (APM) dashboard for **TachyonPulse**, built with React and Vite. Visualizes live folded call stacks as interactive flame graphs and surfaces `asyncio` event-loop blocking alerts across `all`, `cpu`, `wall`, `gil`, and `exception` profiling modes.

---

## Tech Stack

- **Framework:** React + Vite (`frontend/`)
- **Visualization:** `d3`, `d3-flame-graph`
- **Linting & Build:** ESLint, Vite bundler
- **Data Contract:** [`docs/schema.json`](../docs/schema.json) (`TachyonPulse Shared Telemetry Schema`)

---

## Project Structure

```text
frontend/
├── public/
│   ├── favicon.svg
│   └── icons.svg
├── src/
│   ├── assets/
│   ├── components/
│   │   ├── AlertPanel.jsx       # Displays asyncio event-loop blocker warnings/critical alerts
│   │   ├── FlameControls.jsx    # Profiling mode selector, frame search, zoom reset & mock/live toggle
│   │   ├── FlameGraph.jsx       # Responsive d3-flame-graph visualization & frame inspector
│   │   └── Header.jsx           # Application header, target PID, and stream connection status
│   ├── hooks/
│   │   └── useTelemetry.js      # Manages WebSocket telemetry stream & offline mock fallback
│   ├── mocks/
│   │   └── flameData.json       # Schema-compliant mock stack aggregates, alerts, & WS frames
│   ├── utils/
│   │   └── flameTree.js         # Converts semicolon-delimited call stacks into hierarchical trees
│   ├── App.css
│   ├── App.jsx
│   ├── index.css
│   └── main.jsx
├── eslint.config.js
├── index.html
├── package.json
└── vite.config.js
```

---

## Setup & Commands

Run commands from inside the `frontend/` directory:

```powershell
npm install
npm run dev
npm run lint
npm run build
```

### Environment Variables

- `VITE_WS_URL` (optional): WebSocket endpoint for live telemetry streaming. Defaults to `ws://127.0.0.1:8000/ws/stream` when unset.

---

## Key Modules

- **`src/utils/flameTree.js` (`buildFlameTree`)**: Transforms semicolon-delimited `stack` strings and `sample_count` entries into `{ name, value, children }` nodes sorted by descending sample count.
- **`src/hooks/useTelemetry.js` (`useTelemetry`)**: Connects to `VITE_WS_URL` for `stack_update`, `blocker_alert`, and `status` events per `docs/schema.json` (accepting `data` or `payload` message fields), and falls back to `src/mocks/flameData.json` in mock mode.
- **`src/components/FlameGraph.jsx`**: Filters aggregates by active profiling mode and search query, tracks width via `ResizeObserver`, renders `d3-flame-graph`, shows hover tooltips (sample count and percentage share) plus click inspection, and exposes `resetZoom()`.
- **`src/components/FlameControls.jsx`**: Provides mode filters (`all`, `cpu`, `wall`, `gil`, `exception`), frame search input, Mock vs. Live WS toggle, zoom reset button, and connection status indicator.
- **`src/components/AlertPanel.jsx`**: Renders `warning` and `critical` blocker alerts with coroutine name, measured vs. threshold duration (`ms`), and message.

---

## Verification & Week 1 Status

Run `npm run lint` and `npm run build` inside `frontend/` and confirm zero errors.
- **Lint & Production Build:** Verified (`0` ESLint errors; clean `vite build` output).
- **Mock Telemetry Mode:** Verified offline rendering, hover tooltips, click-to-zoom, mode/search filtering, and blocker alerts using `src/mocks/flameData.json`.
- **Live WebSocket Integration:** Schema-aligned (`msg.data ?? msg.payload`) against `docs/schema.json` on `ws://localhost:8000/ws/telemetry`; falls back cleanly to `disconnected` / Mock mode when port `8000` is inactive.
