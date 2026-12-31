# TachyonPulse — Final Viva Notes (Member 4 · Track B)

**Author:** Anmol Singh  
**Branch:** `Anmol-Singh`  
**Role:** Track B Frontend Dashboard Developer (React + Vite)  
**Scope:** Real-time & static flamegraph visualization, WebSocket telemetry sync, event-loop blocker alerts, hung-process dump viewer, and standalone HTML report export.

---

## 1. Architecture Overview

The dashboard (`dashboard/`) is a React + Vite application decoupled from the Python FastAPI profiler backend via a normalized telemetry schema and dual data sources:

- **Mock Mode (Default):** Loads static snapshot fixtures (`src/mocks/week2_capture.json` with fallback to `src/mocks/flameData.json`) via `useTelemetry.js`.
- **Live Mode:** Connects to `ws://127.0.0.1:8000/ws/profile` (configurable via `VITE_WS_PROFILE_URL`) via `useWebSocket.js` and streams real-time events into a centralized React Context store (`flameStore.jsx`).
- **Error Isolation:** Individual `ErrorBoundary.jsx` wrappers isolate the live stream, alert panel, flamegraph, and hung-dump viewer so a malformed payload or chart error never blanks the entire dashboard.

---

## 2. `d3-flame-graph` Integration (`FlameGraph.jsx`, `AsyncFlame.jsx`, `flameTree.js`)

- **Tree Construction:** `buildFlameTree()` converts flat `;`-delimited stack aggregate strings into the hierarchical `{ name, value, children }` format expected by `d3-flame-graph`, scoped per active PID and view (`async` vs. `thread`).
- **Inverted Icicle Layout:** Configured with `.inverted(true)` and `.cellHeight(22)` inside a scrollable container (`minHeight: 240`, `maxHeight: 420`) so deep live stacks expand cleanly without creating vertical headroom artifacts.
- **View Separation & Color Palettes:** `AsyncFlame.jsx` splits `async` coroutine await-chains (cool blue/teal palette) from `thread` OS thread stacks (warm amber/red palette) using `inferStackView()`.
- **Search & Alert Highlighting (`frameMatcher.js`):**
  - Search highlighting (`applySearchHighlight`) dims non-matching nodes and outlines matched/focused frames without destroying and rebuilding the D3 SVG on every query change.
  - Clicking an alert in `AlertPanel` invokes `highlightFlamegraphFrame()` to highlight culprit frame(s) directly inside the rendered flamegraph, with a clear badge and one-click reset.
- **Hover & Layout Stability (`src/styles/flame.css`):**
  - Fixed-height readout slots (`32px` hover banner and `minHeight: 24px` inspected readout) prevent vertical layout shift when hovering or clicking frames.
  - `overflow-anchor: none` and `contain: layout style` prevent scroll anchoring jitter during redraws.
  - `transform: none` is applied strictly to `.d3-flame-graph rect` (not `<g>` groups) so D3's own zoom/position transforms remain intact.
  - `ResizeObserver` width measurements are debounced via `requestAnimationFrame` with horizontal padding subtracted to avoid scrollbar oscillation.

---

## 3. WebSocket Telemetry & State Management (`useWebSocket.js`, `telemetrySchema.js`, `flameStore.jsx`)

- **Envelope Unwrapping & Schema Normalization:** Handles `{ event, data, timestamp }` payloads and normalizes backend aliases (`metadata.pid`/`pid`, `stack_aggregates`/`aggregates`, `alerts`/`blocker_alerts`, and weights such as `sample_count`, `count`, `samples`, `percentage`, `value`).
- **Supported Event Types:**
  - `status`: Updates connection/profiler state.
  - `stack_update` / `stack_aggregate`: Feeds live flamegraph updates (2-second cadence) and differential view baselines.
  - `blocker_alert`: Appends severity-coded (`critical` / `warning`) event-loop blocker alerts with deduplication and capped buffer guards.
  - `hang_dump`: Populates `HangViewer.jsx` with one-shot `async_tasks` and `threads` tracebacks on health-check timeouts.
- **Resilience:** `useWebSocket.js` implements exponential backoff reconnection with jitter, retry counters, last-error surfacing, and manual connect/disconnect controls.
- **Local Verification:** Verified offline using `dashboard/scripts/mock-ws-server.mjs`, which emits realistic `/ws/profile` telemetry on port `8000` without requiring the full Track A backend.

---

## 4. Alerts, Differential View & Hung-Dump Viewer

- **`LiveAlerts.jsx` & `AlertPanel.jsx`:** Synchronizes alerts with the active stream, provides segmented severity filter pills (`All`, `Critical`, `Warning`), tracks unread/new alert counts, and guards highlight selection against capped buffers.
- **`DiffToggle.jsx`:** Captures a baseline snapshot and computes frame-by-frame deltas keyed by `view_type | mode | stack` to highlight `+%` regressions (red) and `-%` improvements (green).
- **`HangViewer.jsx`:** Displays `hang_dump` snapshots with `All` / `Async Tasks` / `OS Threads` filters, text search, copy-traceback, and JSON export.

---

## 5. Standalone Offline HTML Report Export (`exportHtml.js`, `src/styles/export.css`)

- Generates a self-contained `.html` report directly in the browser with no external network dependencies.
- Embeds styles via Vite `?raw` import (`export.css`), escapes embedded `<style>` tags safely, and serializes the active flamegraph SVG, blocker alerts table, and hung-process snapshots.
- Includes `@media print` rules so the exported report prints cleanly to PDF/paper (verified in `docs/screenshots/report-print-preview.png`).

---

## 6. Key Viva Q&A Prep

1. **Why use `overflow-anchor: none` and fixed-height hover slots in `FlameGraph.jsx`?**  
   Previously, conditionally mounting the hover banner shifted the SVG and `Hung-Dump Viewer` down on every mouseover. Pinning the banner height and disabling browser scroll anchoring eliminates layout jitter while keeping D3 zoom transforms intact.
2. **How do you prevent search/filter updates from resetting D3 zoom or causing flicker?**  
   Search highlighting (`applySearchHighlight`) and alert matching (`highlightFlamegraphFrame`) run in a separate `useEffect` that only updates SVG `rect` styles/opacity, instead of tearing down and recreating the entire `d3-flame-graph` chart instance.
3. **How does the dashboard handle backend schema differences?**  
   `telemetrySchema.js` acts as an anti-corruption layer between the WebSocket stream and React components, unwrapping envelopes and normalizing field aliases before data reaches `flameStore.jsx`.
4. **Why is the HTML export self-contained instead of linking external CSS?**  
   Using Vite `?raw` imports to inline `export.css` ensures reports open identically offline or when shared as single attachments for post-mortem reviews.

---

## 7. Verification Artifacts

- **README:** `dashboard/README.md`
- **Live Dashboard:** `docs/screenshots/dashboard_live.png`
- **Hung-Dump Viewer:** `docs/screenshots/hang_viewer.png`
- **Report Print Preview:** `docs/screenshots/report-print-preview.png`
- **Sample Report (Day 9):** `docs/sample_report.html`