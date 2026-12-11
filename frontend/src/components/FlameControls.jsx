const MODES = ["all", "cpu", "wall", "gil", "exception"];

export default function FlameControls({
  mode,
  onModeChange,
  searchQuery,
  onSearchChange,
  useMock,
  onToggleMock,
  status,
  onResetZoom,
}) {
  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "space-between",
        alignItems: "center",
        gap: 12,
        padding: 12,
        borderRadius: 8,
        border: "1px solid #e2e8f0",
        background: "#f8fafc",
        marginBottom: 16,
      }}
    >
      <div role="group" aria-label="Profiling mode filter" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {MODES.map((itemMode) => {
          const active = mode === itemMode;
          return (
            <button
              key={itemMode}
              type="button"
              onClick={() => onModeChange(itemMode)}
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

      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <input
          type="search"
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Filter stack frame..."
          aria-label="Filter stack frame"
          style={{
            padding: "6px 10px",
            borderRadius: 6,
            border: "1px solid #cbd5e1",
            fontSize: 13,
            minWidth: 180,
          }}
        />

        <button
          type="button"
          onClick={() => onToggleMock(!useMock)}
          style={{
            padding: "6px 12px",
            borderRadius: 6,
            border: "1px solid #0f172a",
            background: useMock ? "#ffffff" : "#0f172a",
            color: useMock ? "#0f172a" : "#ffffff",
            cursor: "pointer",
            fontSize: 12,
            fontWeight: 600,
          }}
        >
          {useMock ? "Switch to Live WS" : "Switch to Mock"}
        </button>

        {typeof onResetZoom === "function" && (
          <button
            type="button"
            onClick={onResetZoom}
            style={{
              padding: "6px 10px",
              borderRadius: 6,
              border: "1px solid #cbd5e1",
              background: "#ffffff",
              color: "#0f172a",
              cursor: "pointer",
              fontSize: 12,
            }}
          >
            Reset Zoom
          </button>
        )}

        <span style={{ fontSize: 12, color: "#475569" }}>
          Status: <strong>{status}</strong>
        </span>
      </div>
    </div>
  );
}
