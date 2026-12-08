import { useRef, useState } from "react";
import AlertPanel from "./components/AlertPanel";
import FlameControls from "./components/FlameControls";
import FlameGraph from "./components/FlameGraph";
import { useTelemetry } from "./hooks/useTelemetry";

export default function App() {
  const [mode, setMode] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const flameGraphRef = useRef(null);

  const { pid, aggregates, alerts, status, useMock, setUseMock } = useTelemetry();

  const handleResetZoom = () => {
    flameGraphRef.current?.resetZoom();
  };

  return (
    <main style={{ maxWidth: 1180, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <header style={{ marginBottom: 18 }}>
        <h1 style={{ margin: 0, fontSize: 24 }}>TachyonPulse APM</h1>
        <p style={{ margin: "4px 0 0", color: "#64748b", fontSize: 14 }}>
          Target PID: {pid ?? "N/A"} · Source: {useMock ? "Mock Fixture" : "Live Telemetry Stream"}
        </p>
      </header>

      <FlameControls
        mode={mode}
        onModeChange={setMode}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        useMock={useMock}
        onToggleMock={setUseMock}
        status={status}
        onResetZoom={handleResetZoom}
      />

      <AlertPanel alerts={alerts} />

      <FlameGraph
        ref={flameGraphRef}
        aggregates={aggregates}
        mode={mode}
        searchQuery={searchQuery}
        pid={pid}
      />
    </main>
  );
}