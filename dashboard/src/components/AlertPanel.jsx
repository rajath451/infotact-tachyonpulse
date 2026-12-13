import { useState } from "react";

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

function getStackFrames(stack) {
  if (!stack) return [];
  if (Array.isArray(stack)) return stack.filter(Boolean);
  if (typeof stack === "string") {
    return stack
      .split(";")
      .map((frame) => frame.trim())
      .filter(Boolean);
  }
  return [];
}

function getCulprit(alert, frames) {
  if (alert.culprit) return alert.culprit;
  if (frames.length > 0) return frames[frames.length - 1];
  return "unknown_culprit";
}

export default function AlertPanel({ alerts = [] }) {
  const [expandedIndex, setExpandedIndex] = useState(null);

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
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 10,
        }}
      >
        <h2 style={{ margin: 0, fontSize: 16 }}>Event-Loop Blocker Alerts</h2>
        <span style={{ fontSize: 12, color: "#64748b" }}>{alerts.length} active</span>
      </div>

      {alerts.length === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>
          No event-loop blocker alerts detected.
        </p>
      ) : (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          {alerts.map((alert, idx) => {
            const sev = alert.severity === "critical" ? "critical" : "warning";
            const palette = SEVERITY_STYLES[sev];
            const frames = getStackFrames(alert.stack);
            const culprit = getCulprit(alert, frames);
            const durationMs = Number(alert.duration_ms ?? 0);
            const thresholdMs = Number(alert.threshold_ms ?? 0);
            const overrunMs = Math.max(0, durationMs - thresholdMs);
            const isExpanded = expandedIndex === idx;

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
                <div style={{ flex: 1 }}>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      marginBottom: 4,
                      flexWrap: "wrap",
                    }}
                  >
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
                    <span style={{ fontSize: 12, color: "#475569" }}>
                      Culprit: <code>{culprit}</code>
                    </span>
                  </div>

                  <p style={{ margin: 0, fontSize: 13, color: "#1e293b" }}>
                    {alert.message || "Event-loop block threshold exceeded."}
                  </p>

                  {frames.length > 0 && (
                    <div style={{ marginTop: 6 }}>
                      <button
                        type="button"
                        onClick={() => setExpandedIndex(isExpanded ? null : idx)}
                        style={{
                          fontSize: 11,
                          padding: "2px 7px",
                          borderRadius: 4,
                          border: "1px solid #cbd5e1",
                          background: "#ffffff",
                          color: "#0f172a",
                          cursor: "pointer",
                        }}
                      >
                        {isExpanded ? "Hide stack" : `Stack (${frames.length})`}
                      </button>

                      {isExpanded && (
                        <pre
                          style={{
                            margin: "6px 0 0",
                            padding: 8,
                            borderRadius: 4,
                            background: "#0f172a",
                            color: "#e2e8f0",
                            fontSize: 11,
                            overflowX: "auto",
                          }}
                        >
                          {frames.join("\n → ")}
                        </pre>
                      )}
                    </div>
                  )}
                </div>

                <div
                  style={{
                    textAlign: "right",
                    fontSize: 12,
                    color: "#334155",
                    whiteSpace: "nowrap",
                  }}
                >
                  <div>
                    <strong>{alert.duration_ms ?? 0} ms</strong> / {alert.threshold_ms ?? 0} ms
                  </div>
                  {overrunMs > 0 && (
                    <div style={{ color: "#b91c1c", fontSize: 11, marginTop: 1 }}>
                      +{overrunMs.toFixed(1)} ms
                    </div>
                  )}
                  {alert.timestamp && (
                    <div style={{ color: "#64748b", marginTop: 2 }}>{alert.timestamp}</div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}