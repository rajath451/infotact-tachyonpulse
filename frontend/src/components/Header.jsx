function formatModeLabel(mode) {
  if (!mode || mode === "all") return "ALL MODES";
  return mode.toUpperCase();
}

function Header({
  pid = "unknown",
  mode = "all",
  source = "mock",
  status = "mock",
}) {
  const isLive = source === "live";

  return (
    <header
      style={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "space-between",
        alignItems: "center",
        gap: 12,
        padding: "14px 18px",
        borderRadius: 8,
        border: "1px solid #e2e8f0",
        background: "#ffffff",
      }}
    >
      <div>
        <h1 style={{ margin: 0, fontSize: 20, color: "#0f172a" }}>
          TachyonPulse APM
        </h1>
        <p style={{ margin: "2px 0 0", fontSize: 12, color: "#475569" }}>
          Real-time call-stack flame graph &amp; event-loop blocker monitor
        </p>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
        <span
          style={{
            padding: "4px 10px",
            borderRadius: 999,
            fontSize: 12,
            fontWeight: 600,
            background: "#f1f5f9",
            color: "#0f172a",
          }}
        >
          PID: {pid}
        </span>

        <span
          style={{
            padding: "4px 10px",
            borderRadius: 999,
            fontSize: 12,
            fontWeight: 600,
            background: "#eff6ff",
            color: "#1d4ed8",
          }}
        >
          Mode: {formatModeLabel(mode)}
        </span>

        <span
          style={{
            padding: "4px 10px",
            borderRadius: 999,
            fontSize: 12,
            fontWeight: 600,
            background: isLive ? "#ecfdf5" : "#fefce8",
            color: isLive ? "#047857" : "#a16207",
          }}
        >
          {isLive ? `Live WS (${status})` : "Mock Fixture"}
        </span>
      </div>
    </header>
  );
}

export default Header;
