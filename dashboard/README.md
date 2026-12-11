# TachyonPulse Dashboard

Real-time Application Performance Monitoring (APM) dashboard for **TachyonPulse**, built with React and Vite. Visualizes live folded call stacks as interactive flame graphs and surfaces `asyncio` event-loop blocking alerts across `all`, `cpu`, `wall`, `gil`, and `exception` profiling modes.

---

## Tech Stack

- **Framework:** React + Vite (`dashboard/`)
- **Visualization:** `d3`, `d3-flame-graph`
- **Linting & Build:** ESLint, Vite bundler
- **Data Contract:** [`docs/schema.json`](../docs/schema.json) (`TachyonPulse Shared Telemetry Schema`)

---

## Project Structure

```text
dashboard/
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