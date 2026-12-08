const SEVERITY_STYLES = {
  critical: {
    border: "1px solid #ef4444",
    background: "#fef2f2",
    badgeBg: "#dc2626",
    badgeText: "#ffffff",
  },
  warning: {
    border: "1px solid #f59e0b",
    background: "#fffbeb",
    badgeBg: "#d97706",
    badgeText: "#ffffff",
  },
};

export default function AlertPanel({ alerts = [] }) {
  return (
    <section
      aria-label="Event-loop blocker alerts"
      style={{
        border: "1px solid #e2e8f0",
        borderRadius: 8,
        padding: 14,
        background: "#ffffff",
        marginBottom: 18,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
        <h2 style={{ margin: 0, fontSize: 16 }}>Event-Loop Blocker Alerts</h2>
        <span style={{ fontSize: 12, color: "#64748b" }}>{alerts.length} active</span>
      </div>

      {alerts.length === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>No event-loop blocker alerts detected.</p>
      ) : (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          {alerts.map((alert, idx) => {
            const sev = alert.severity === "critical" ? "critical" : "warning";
            const palette = SEVERITY_STYLES[sev];

            return (
              <li
                key={`${alert.timestamp ?? "alert"}-${alert.coroutine ?? "coro"}-${idx}`}
                style={{
                  border: palette.border,
                  background: palette.background,
                  borderRadius: 6,
                  padding: "10px 12px",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: 12,
                }}
              >
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
                    <span
                      style={{
                        background: palette.badgeBg,
                        color: palette.badgeText,
                        fontSize: 11,
                        fontWeight: 700,
                        textTransform: "uppercase",
                        padding: "2px 7px",
                        borderRadius: 4,
                      }}
                    >
                      {sev}
                    </span>
                    <strong style={{ fontSize: 13 }}>{alert.coroutine || "unknown_coroutine"}</strong>
                  </div>
                  <p style={{ margin: 0, fontSize: 13, color: "#1e293b" }}>
                    {alert.message || "Event-loop block threshold exceeded."}
                  </p>
                </div>

                <div style={{ textAlign: "right", fontSize: 12, color: "#334155", whiteSpace: "nowrap" }}>
                  <div>
                    <strong>{alert.duration_ms ?? 0} ms</strong> / {alert.threshold_ms ?? 0} ms
                  </div>
                  {alert.timestamp && <div style={{ color: "#64748b", marginTop: 2 }}>{alert.timestamp}</div>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
