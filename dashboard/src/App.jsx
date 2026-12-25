import { useEffect, useMemo, useRef, useState } from "react";
import Header from "./components/Header";
import LiveAlerts from "./components/LiveAlerts";
import DiffToggle from "./components/DiffToggle";
import FlameControls from "./components/FlameControls";
import ViewTabs from "./components/ViewTabs";
import AsyncFlame from "./components/AsyncFlame";
import LiveFlame from "./components/LiveFlame";
import ConnectionBadge from "./components/ConnectionBadge";
import ErrorBoundary from "./components/ErrorBoundary";
import { useTelemetry } from "./hooks/useTelemetry";
import { useWebSocket } from "./hooks/useWebSocket";
import { hasMatchingFrame } from "./utils/telemetrySchema";
import { FlameStoreProvider } from "./state/flameStore.jsx";
import { useFlameActions, useFlameState } from "./state/flameStoreContext.js";
import "./styles/flame.css";

function inferStackView(entry) {
  if (entry?.view_type === "async" || entry?.view_type === "thread") {
    return entry.view_type;
  }
  const stackStr = String(entry?.stack ?? "");
  if (/\bThread-|MainThread|threading\.Thread|ThreadPoolExecutor\b/i.test(stackStr)) {
    return "thread";
  }
  return "async";
}

function DashboardShell() {
  const [mode, setMode] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [stackView, setStackView] = useState("async");
  const [showLiveStream, setShowLiveStream] = useState(true);
  const [diffEnabled, setDiffEnabled] = useState(false);
  const [selectedAlertState, setSelectedAlertState] = useState(null);
  const flameGraphRef = useRef(null);

  const telemetry = useTelemetry();
  const { hydrateTelemetry, setUseMock } = useFlameActions();
  const { pid, aggregates, alerts, status, useMock } = useFlameState();

  const {
    connectionState,
    retryCount,
    lastError,
    connect,
    disconnect,
  } = useWebSocket({
    enabled: !useMock,
    baseDelayMs: 1000,
    maxDelayMs: 15000,
  });

  const {
    pid: telemetryPid,
    aggregates: telemetryAggregates,
    alerts: telemetryAlerts,
    status: telemetryStatus,
    useMock: telemetryUseMock,
    setUseMock: setTelemetryUseMock,
  } = telemetry;

  useEffect(() => {
    if (!telemetryUseMock) return;
    hydrateTelemetry({
      pid: telemetryPid,
      aggregates: telemetryAggregates,
      alerts: telemetryAlerts,
      status: telemetryStatus,
      useMock: telemetryUseMock,
    });
  }, [
    hydrateTelemetry,
    telemetryPid,
    telemetryAggregates,
    telemetryAlerts,
    telemetryStatus,
    telemetryUseMock,
  ]);

  const handleToggleMock = (nextUseMock) => {
    setUseMock(nextUseMock);
    setTelemetryUseMock?.(nextUseMock);
  };

  const { asyncCount, threadCount } = useMemo(() => {
    let asyncTotal = 0;
    let threadTotal = 0;
    for (const item of aggregates ?? []) {
      if (inferStackView(item) === "thread") {
        threadTotal += 1;
      } else {
        asyncTotal += 1;
      }
    }
    return { asyncCount: asyncTotal, threadCount: threadTotal };
  }, [aggregates]);

  const visibleAggregates = useMemo(() => {
    return (aggregates ?? []).filter((item) => {
      const matchesView = inferStackView(item) === stackView;
      const matchesMode =
        mode === "all" || !item?.mode || item.mode === mode;
      return matchesView && matchesMode;
    });
  }, [aggregates, mode, stackView]);

  const selectedAlert = selectedAlertState?.alert ?? null;

  const validSelectedAlertIndex = useMemo(() => {
    const idx = selectedAlertState?.index;
    if (idx == null || !Array.isArray(alerts) || alerts.length === 0) {
      return null;
    }
    if (idx >= 0 && idx < alerts.length && alerts[idx] === selectedAlert) {
      return idx;
    }
    const matchedIdx = selectedAlert ? alerts.indexOf(selectedAlert) : -1;
    return matchedIdx >= 0 ? matchedIdx : null;
  }, [alerts, selectedAlert, selectedAlertState?.index]);

  const effectiveSelectedAlert =
    validSelectedAlertIndex != null ? alerts[validSelectedAlertIndex] : null;

  const hasFrameMatch = useMemo(
    () => hasMatchingFrame(effectiveSelectedAlert, visibleAggregates),
    [effectiveSelectedAlert, visibleAggregates]
  );

  const handleResetZoom = () => {
    flameGraphRef.current?.resetZoom();
    setSelectedAlertState(null);
  };

  const handleSelectLiveFrame = (item) => {
    if (!item?.stack) return;
    setSearchQuery(String(item.stack).split(";").pop() ?? "");
  };

  return (
    <main style={{ maxWidth: 1180, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <div style={{ marginBottom: 18 }}>
        <Header
          pid={pid ?? "N/A"}
          mode={mode}
          source={useMock ? "mock" : "live"}
          status={useMock ? status : connectionState}
        />
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            marginTop: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ConnectionBadge
              status={useMock ? "idle" : connectionState}
              retryCount={retryCount}
            />
            {!useMock && lastError ? (
              <span style={{ fontSize: 12, color: "#991b1b" }}>{lastError}</span>
            ) : null}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {!useMock ? (
              <button
                type="button"
                onClick={connectionState === "disconnected" ? connect : disconnect}
              >
                {connectionState === "disconnected" ? "Reconnect WS" : "Disconnect WS"}
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => setShowLiveStream((prev) => !prev)}
            >
              {showLiveStream ? "Hide Live Stream" : "Show Live Stream"}
            </button>
          </div>
        </div>
      </div>

      <FlameControls
        mode={mode}
        onModeChange={setMode}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        useMock={useMock}
        onToggleMock={handleToggleMock}
        status={useMock ? status : connectionState}
        onResetZoom={handleResetZoom}
      />

      {showLiveStream && !useMock ? (
        <div style={{ marginBottom: 18 }}>
          <ErrorBoundary
            label="Live WebSocket Flame Stream"
            onReset={() => setShowLiveStream(true)}
          >
            <LiveFlame
              intervalMs={2000}
              onSelectFrame={handleSelectLiveFrame}
            />
          </ErrorBoundary>
        </div>
      ) : null}

      <ErrorBoundary
        label="Event-Loop Blocker Alerts"
        onReset={() => setSelectedAlertState(null)}
      >
        <LiveAlerts
          source={useMock ? "mock" : "live"}
          connectionState={connectionState}
          retryCount={retryCount}
          lastError={lastError}
          selectedAlertIndex={validSelectedAlertIndex}
          selectedAlert={effectiveSelectedAlert}
          hasFrameMatch={hasFrameMatch}
          onSelectAlert={setSelectedAlertState}
          onClearHighlight={() => setSelectedAlertState(null)}
        />
      </ErrorBoundary>

      <DiffToggle
        diffEnabled={diffEnabled}
        onToggleDiff={setDiffEnabled}
        aggregates={visibleAggregates}
        onSelectFrame={handleSelectLiveFrame}
      />

      <ViewTabs
        activeView={stackView}
        onChangeView={setStackView}
        asyncCount={asyncCount}
        threadCount={threadCount}
      />

      <ErrorBoundary
        label="FlameGraph Visualization"
        onReset={() => {
          flameGraphRef.current?.resetZoom?.();
          setSelectedAlertState(null);
        }}
      >
        <AsyncFlame
          ref={flameGraphRef}
          aggregates={visibleAggregates}
          mode={mode}
          stackView={stackView}
          searchQuery={searchQuery}
          pid={pid}
          selectedAlert={effectiveSelectedAlert}
          onClearAlert={() => setSelectedAlertState(null)}
        />
      </ErrorBoundary>
    </main>
  );
}

export default function App() {
  return (
    <FlameStoreProvider>
      <DashboardShell />
    </FlameStoreProvider>
  );
}