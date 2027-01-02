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
  if (alert?.culprit) return alert.culprit;
  if (frames.length > 0) return frames[frames.length - 1];
  return alert?.coroutine || "unknown_culprit";
}

function formatAlertTime(value) {
  if (!value) return null;
  const date =
    typeof value === "number"
      ? new Date(value < 1e12 ? value * 1000 : value)
      : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleTimeString([], {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function isSameAlert(a, b) {
  if (!a || !b) return false;
  if (a === b) return true;
  if (a.id != null && b.id != null) return String(a.id) === String(b.id);
  return (
    a.timestamp === b.timestamp &&
    a.coroutine === b.coroutine &&
    a.message === b.message &&
    a.pid === b.pid
  );
}

export default function AlertPanel({
  alerts = [],
  selectedAlertIndex = null,
  selectedAlert = null,
  hasFrameMatch = true,
  onSelectAlert,
  onClearHighlight,
}) {
  const [expandedAlert, setExpandedAlert] = useState(null);

  const activeAlert =
    selectedAlert ??
    (typeof selectedAlertIndex === "number" ? alerts[selectedAlertIndex] ?? null : null);

  const hasSelection = activeAlert !== null || selectedAlertIndex !== null;

  const handleClear = () => {
    if (onClearHighlight) {
      onClearHighlight();
      return;
    }
    onSelectAlert?.(null);
  };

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
          gap: 10,
          marginBottom: 10,
        }}
      >
        <h2 style={{ margin: 0, fontSize: 16 }}>Event-Loop Blocker Alerts</h2>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {hasSelection && (
            <button
              type="button"
              onClick={handleClear}
              style={{
                fontSize: 11,
                padding: "3px 8px",
                borderRadius: 4,
                border: "1px solid #cbd5e1",
                background: "#f8fafc",
                color: "#0f172a",
                cursor: "pointer",
              }}
            >
              Clear highlight
            </button>
          )}
          <span style={{ fontSize: 12, color: "#64748b" }}>{alerts.length} active</span>
        </div>
      </div>

      {alerts.length === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>
          No event-loop blocker alerts detected.
        </p>
      ) : (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          {alerts.map((alert, idx) => {
            const sev = String(alert?.severity ?? "warning").toLowerCase() === "critical"
              ? "critical"
              : "warning";
            const palette = SEVERITY_STYLES[sev];
            const frames = getStackFrames(alert?.stack);
            const culprit = getCulprit(alert, frames);

            const rawDuration = Number(alert?.duration_ms);
            const rawThreshold = Number(alert?.threshold_ms);
            const hasDuration = Number.isFinite(rawDuration);
            const hasThreshold = Number.isFinite(rawThreshold);
            const overrunMs =
              hasDuration && hasThreshold ? Math.max(0, rawDuration - rawThreshold) : 0;

            const itemKey = `${alert?.id ?? ""}-${alert?.timestamp ?? "alert"}-${alert?.coroutine ?? "coro"}-${idx}`;
            const isExpanded = expandedAlert !== null && isSameAlert(expandedAlert, alert);
            const isSelected =
              (selectedAlert != null && isSameAlert(alert, selectedAlert)) ||
              (selectedAlert == null && selectedAlertIndex === idx);

            const formattedTime = formatAlertTime(alert?.timestamp);

            return (
              <li
                key={itemKey}
                onClick={() => {
                  if (isSelected) {
                    handleClear();
                  } else {
                    onSelectAlert?.({ alert, index: idx });
                  }
                }}
                style={{
                  border: isSelected ? "2px solid #0f172a" : palette.border,
                  background: palette.background,
                  borderRadius: 6,
                  padding: "10px 12px",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: 12,
                  cursor: onSelectAlert ? "pointer" : "default",
                  boxShadow: isSelected ? "0 0 0 2px rgba(15, 23, 42, 0.15)" : "none",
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
                    <strong style={{ fontSize: 13 }}>{alert?.coroutine || "unknown_coroutine"}</strong>
                    <span style={{ fontSize: 12, color: "#475569" }}>
                      Culprit: <code>{culprit}</code>
                    </span>
                    {alert?.pid != null && (
                      <span style={{ fontSize: 12, color: "#475569" }}>PID {alert.pid}</span>
                    )}
                    {isSelected && (
                      <span
                        style={{
                          fontSize: 11,
                          fontWeight: 600,
                          color: "#0f172a",
                          background: "#e2e8f0",
                          padding: "1px 6px",
                          borderRadius: 4,
                        }}
                      >
                        {hasFrameMatch ? "Highlighted in flamegraph" : "No frame match"}
                      </span>
                    )}
                  </div>

                  <p style={{ margin: 0, fontSize: 13, color: "#1e293b" }}>
                    {alert?.message || "Event-loop block threshold exceeded."}
                  </p>

                  {frames.length > 0 && (
                    <div style={{ marginTop: 6 }}>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setExpandedAlert(isExpanded ? null : alert);
                        }}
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
                    <strong>{hasDuration ? `${rawDuration} ms` : "—"}</strong>
                    {hasThreshold ? ` / ${rawThreshold} ms` : ""}
                  </div>
                  {overrunMs > 0 && (
                    <div style={{ color: "#b91c1c", fontSize: 11, marginTop: 1 }}>
                      +{overrunMs.toFixed(1)} ms
                    </div>
                  )}
                  {formattedTime && (
                    <div style={{ color: "#64748b", marginTop: 2 }}>{formattedTime}</div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {activeAlert && !hasFrameMatch && (
        <div
          role="status"
          style={{
            marginTop: 10,
            padding: "8px 12px",
            fontSize: 12,
            borderRadius: 6,
            background: "#fffbeb",
            border: "1px solid #f59e0b",
            color: "#92400e",
          }}
        >
          No matching frame for{" "}
          <code>{activeAlert.culprit || activeAlert.coroutine || "unknown_culprit"}</code> in the
          current stack window.
        </div>
      )}
    </section>
  );
}