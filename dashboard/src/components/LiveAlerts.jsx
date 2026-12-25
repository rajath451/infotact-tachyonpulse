import { useEffect, useRef, useState } from "react";
import AlertPanel from "./AlertPanel";
import { useFlameState } from "../state/flameStoreContext.js";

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
  const prevCountRef = useRef(alerts.length);
  const [newAlertCount, setNewAlertCount] = useState(0);

  useEffect(() => {
    const currentCount = alerts.length;
    if (currentCount > prevCountRef.current) {
      setNewAlertCount((prev) => prev + (currentCount - prevCountRef.current));
    }
    prevCountRef.current = currentCount;
  }, [alerts.length]);

  const handleSelectAlert = (entry) => {
    setNewAlertCount(0);
    onSelectAlert?.(entry);
  };

  const handleClear = () => {
    setNewAlertCount(0);
    onClearHighlight?.();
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
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <strong>Live Alert Sync</strong>
          <span>{isLive ? `WS: ${effectiveStatus}` : `Mock: ${effectiveStatus}`}</span>
          {isLive && retryCount > 0 ? <span>(retries: {retryCount})</span> : null}
          {newAlertCount > 0 ? (
            <button type="button" onClick={() => setNewAlertCount(0)}>
              {newAlertCount} new alert{newAlertCount === 1 ? "" : "s"}
            </button>
          ) : null}
        </div>
        {isLive && lastError ? (
          <span style={{ color: "#991b1b" }}>{lastError}</span>
        ) : null}
      </div>

      <AlertPanel
        alerts={alerts}
        selectedAlertIndex={selectedAlertIndex}
        selectedAlert={selectedAlert}
        hasFrameMatch={hasFrameMatch}
        onSelectAlert={handleSelectAlert}
        onClearHighlight={handleClear}
      />
    </section>
  );
}