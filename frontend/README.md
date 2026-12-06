# TachyonPulse Frontend

Real-time Application Performance Monitoring (APM) dashboard for **TachyonPulse**, built with React and Vite. Visualizes live folded call stacks as interactive flamegraphs and surfaces `asyncio` event-loop blocking alerts across `cpu`, `wall`, `gil`, and `exception` profiling modes.

---

## Tech Stack

- **Framework:** React + Vite (`frontend/`)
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
│   │   ├── FlameControls.jsx    # Profiling mode selector (cpu, wall, gil, exception) & controls
│   │   ├── FlameGraph.jsx       # Interactive flamegraph visualization of folded call stacks
│   │   └── Header.jsx           # Application header, target PID, and stream connection status
│   ├── hooks/
│   │   └── useTelemetry.js      # Manages WebSocket telemetry stream & offline mock fallback
│   ├── mocks/
│   │   └── flameData.json       # Schema-compliant mock stack aggregates, alerts, & WS frames
│   ├── App.css
│   ├── App.jsx
│   ├── index.css
│   └── main.jsx
├── eslint.config.js
├── index.html
├── package.json
└── vite.config.js