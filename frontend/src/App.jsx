
const App = () => {
  return (
    <div className="app-shell">
      <header className="app-header">
        <h1>TachyonPulse APM Dashboard</h1>
        <p>Day 1 Scaffold</p>
      </header>

      <main className="app-main">
        <section className="flamegraph-panel" aria-label="Flamegraph Viewer">
          <h2>Flamegraph & amp; Controls</h2>
          <p>Interactive d3-flame-graph </p>
        </section>

        <aside className="alerts-panel" aria-label="Event-Loop Blocker Alerts">
          <h2>Event-Loop Blocker Alerts</h2>
          <p> 20ms coroutine blocker warnings</p>
        </aside>
      </main>

      <footer className="app-footer">
        <small>Live telemetry stream.</small>
      </footer>
    </div>
  )
}

export default App
