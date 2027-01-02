import { useMemo, useState } from "react";
import AlertPanel from "./AlertPanel";
import { useFlameActions, useFlameState } from "../state/flameStoreContext.js";

const FILTER_ACTIVE_STYLES = {
  all: {
    background: "#0f172a",
    color: "#ffffff",
    border: "1px solid #0f172a",
  },
  critical: {
    background: "#dc2626",
    color: "#ffffff",
    border: "1px solid #dc2626",
  },
  warning: {
    background: "#d97706",
    color: "#ffffff",
    border: "1px solid #d97706",
  },
};

function getFilterButtonStyle(filterKey, isActive) {
  const base = {
    padding: "4px 12px",
    borderRadius: 999,
    fontSize: 12,
    fontWeight: 600,
    lineHeight: 1.2,
    cursor: "pointer",
    transition:
      "background-color 140ms ease, color 140ms ease, border-color 140ms ease",
  };
  if (isActive) {
    return {
      ...base,
      ...(FILTER_ACTIVE_STYLES[filterKey] ?? FILTER_ACTIVE_STYLES.all),
    };
  }
  return {
    ...base,
    background: "#ffffff",
    color: "#334155",
    border: "1px solid #cbd5e1",
  };
}

const NEW_ALERT_BTN_STYLE = {
  padding: "3px 10px",
  borderRadius: 999,
  fontSize: 12,
  fontWeight: 600,
  background: "#fef2f2",
  color: "#991b1b",
  border: "1px solid #fca5a5",
  cursor: "pointer",
};

const CLEAR_BTN_STYLE = {
  padding: "5px 11px",
  borderRadius: 8,
  fontSize: 12,
  fontWeight: 600,
  background: "#f8fafc",
  color: "#334155",
  border: "1px solid #cbd5e1",
  cursor: "pointer",
};

function summarizeSeverities(alerts) {
  let critical = 0;
  let warning = 0;
  for (const alert of alerts) {
    const sev = String(alert?.severity ?? "warning").toLowerCase();
    if (sev === "critical") {
      critical += 1;
    } else {
      warning += 1;
    }
  }
  return { critical, warning };
}

export default function LiveAlerts({
  source = "mock",
  connectionState = "idle",
  retryCount = 0,
  lastError = "",
  selectedAlertIndex = null,
  selectedAlert = null,
  hasFrameMatch = false,
  onSelectAlert,
  onClearHighlight,
}) {
  const { alerts = [], status } = useFlameState();
  const { clearAlerts } = useFlameActions();

  const [severityFilter, setSeverityFilter] = useState("all"); // all | critical | warning
  const [seenAlertCount, setSeenAlertCount] = useState(0);

  const safeAlerts = useMemo(
    () => (Array.isArray(alerts) ? alerts : []),
    [alerts]
  );

  const effectiveSeenCount = Math.min(seenAlertCount, safeAlerts.length);
  const newAlertCount = Math.max(0, safeAlerts.length - effectiveSeenCount);

  const { critical, warning } = useMemo(
    () => summarizeSeverities(safeAlerts),
    [safeAlerts]
  );

  const filteredAlerts = useMemo(() => {
    if (severityFilter === "all") return safeAlerts;
    return safeAlerts.filter(
      (alert) => String(alert?.severity ?? "warning").toLowerCase() === severityFilter
    );
  }, [safeAlerts, severityFilter]);

  const handleAcknowledgeNew = () => {
    setSeenAlertCount(safeAlerts.length);
  };

  const handleSelectAlert = (entry) => {
    setSeenAlertCount(safeAlerts.length);
    onSelectAlert?.(entry);
  };

  const handleClearHighlight = () => {
    setSeenAlertCount(safeAlerts.length);
    onClearHighlight?.();
  };

  const handleClearAlerts = () => {
    setSeenAlertCount(0);
    onClearHighlight?.();
    clearAlerts?.();
  };

  const isLive = source === "live";
  const effectiveStatus = isLive ? connectionState : status;

  return (
    <section aria-label="Live Event-Loop Blocker Alerts">
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
          marginBottom: 8,
          fontSize: 13,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <strong>Live Alert Sync</strong>
          <span>{isLive ? `WS: ${effectiveStatus}` : `Mock: ${effectiveStatus}`}</span>
          {isLive && retryCount > 0 ? <span>(retries: {retryCount})</span> : null}
          <span style={{ color: "#475569" }}>
            Critical: <strong>{critical}</strong> · Warning: <strong>{warning}</strong>
          </span>
          {newAlertCount > 0 ? (
            <button
              type="button"
              onClick={handleAcknowledgeNew}
              style={NEW_ALERT_BTN_STYLE}
            >
              {newAlertCount} new alert{newAlertCount === 1 ? "" : "s"}
            </button>
          ) : null}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <div
            role="group"
            aria-label="Filter alerts by severity"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              padding: 3,
              borderRadius: 999,
              background: "#f1f5f9",
              border: "1px solid #e2e8f0",
            }}
          >
            {["all", "critical", "warning"].map((sev) => {
              const isActive = severityFilter === sev;
              const label =
                sev === "all" ? "All" : sev === "critical" ? "Critical" : "Warning";
              return (
                <button
                  key={sev}
                  type="button"
                  aria-pressed={isActive}
                  onClick={() => setSeverityFilter(sev)}
                  style={getFilterButtonStyle(sev, isActive)}
                >
                  {label}
                </button>
              );
            })}
          </div>
          {safeAlerts.length > 0 ? (
            <button
              type="button"
              onClick={handleClearAlerts}
              style={CLEAR_BTN_STYLE}
            >
              Clear Alerts
            </button>
          ) : null}
          {isLive && lastError ? (
            <span style={{ color: "#991b1b" }}>{lastError}</span>
          ) : null}
        </div>
      </div>

      <AlertPanel
        alerts={filteredAlerts}
        selectedAlertIndex={selectedAlertIndex}
        selectedAlert={selectedAlert}
        hasFrameMatch={hasFrameMatch}
        onSelectAlert={handleSelectAlert}
        onClearHighlight={handleClearHighlight}
      />
    </section>
  );
}