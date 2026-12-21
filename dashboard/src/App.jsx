import { useMemo, useRef, useState } from "react";
import Header from "./components/Header";
import AlertPanel from "./components/AlertPanel";
import FlameControls from "./components/FlameControls";
import ViewTabs from "./components/ViewTabs";
import AsyncFlame from "./components/AsyncFlame";
import ErrorBoundary from "./components/ErrorBoundary";
import { useTelemetry } from "./hooks/useTelemetry";
import { hasMatchingFrame } from "./utils/telemetrySchema";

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

export default function App() {
  const [mode, setMode] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [stackView, setStackView] = useState("async");
  const [selectedAlertState, setSelectedAlertState] = useState(null);
  const flameGraphRef = useRef(null);

  const { pid, aggregates, alerts, status, useMock, setUseMock } = useTelemetry();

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

  const hasFrameMatch = useMemo(
    () => hasMatchingFrame(selectedAlert, visibleAggregates),
    [selectedAlert, visibleAggregates]
  );

  const handleResetZoom = () => {
    flameGraphRef.current?.resetZoom();
    setSelectedAlertState(null);
  };

  return (
    <main style={{ maxWidth: 1180, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <div style={{ marginBottom: 18 }}>
        <Header
          pid={pid ?? "N/A"}
          mode={mode}
          source={useMock ? "mock" : "live"}
          status={status}
        />
      </div>

      <FlameControls
        mode={mode}
        onModeChange={setMode}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        useMock={useMock}
        onToggleMock={setUseMock}
        status={status}
        onResetZoom={handleResetZoom}
      />

      <ErrorBoundary
        label="Event-Loop Blocker Alerts"
        onReset={() => setSelectedAlertState(null)}
      >
        <AlertPanel
          alerts={alerts}
          selectedAlertIndex={selectedAlertState?.index ?? null}
          selectedAlert={selectedAlert}
          hasFrameMatch={hasFrameMatch}
          onSelectAlert={setSelectedAlertState}
          onClearHighlight={() => setSelectedAlertState(null)}
        />
      </ErrorBoundary>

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
          aggregates={aggregates}
          mode={mode}
          stackView={stackView}
          searchQuery={searchQuery}
          pid={pid}
          selectedAlert={selectedAlert}
          onClearAlert={() => setSelectedAlertState(null)}
        />
      </ErrorBoundary>
    </main>
  );
}