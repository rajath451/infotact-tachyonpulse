import { useState } from "react";
import FlameGraph from "./components/FlameGraph";
import flameData from "./mocks/flameData.json";

const MODES = ["all", "cpu", "wall", "gil", "exception"];

export default function App() {
  const [mode, setMode] = useState("all");
  const pid = flameData.metadata?.pid ?? "N/A";

  return (
    <main style={{ maxWidth: 1120, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <header
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          marginBottom: 20,
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>TachyonPulse APM</h1>
          <p style={{ margin: "4px 0 0", color: "#64748b", fontSize: 14 }}>
            Target PID: {pid} · Mock Fixture Mode
          </p>
        </div>

        <div role="group" aria-label="Profiling mode filter" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {MODES.map((itemMode) => {
            const active = mode === itemMode;
            return (
              <button
                key={itemMode}
                type="button"
                onClick={() => setMode(itemMode)}
                style={{
                  padding: "6px 12px",
                  borderRadius: 6,
                  border: active ? "1px solid #0f172a" : "1px solid #cbd5e1",
                  background: active ? "#0f172a" : "#ffffff",
                  color: active ? "#ffffff" : "#0f172a",
                  cursor: "pointer",
                  fontWeight: active ? 600 : 400,
                  textTransform: "uppercase",
                  fontSize: 12,
                }}
              >
                {itemMode}
              </button>
            );
          })}
        </div>
      </header>

      <FlameGraph mode={mode} />
    </main>
  );
}