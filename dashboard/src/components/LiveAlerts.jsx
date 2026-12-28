import { useMemo, useState } from "react";
import AlertPanel from "./AlertPanel";
import { useFlameActions, useFlameState } from "../state/flameStoreContext.js";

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
            <button type="button" onClick={handleAcknowledgeNew}>
              {newAlertCount} new alert{newAlertCount === 1 ? "" : "s"}
            </button>
          ) : null}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          {["all", "critical", "warning"].map((sev) => (
            <button
              key={sev}
              type="button"
              aria-pressed={severityFilter === sev}
              onClick={() => setSeverityFilter(sev)}
            >
              {sev === "all" ? "All" : sev === "critical" ? "Critical" : "Warning"}
            </button>
          ))}
          {safeAlerts.length > 0 ? (
            <button type="button" onClick={handleClearAlerts}>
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