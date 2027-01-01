import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Header from "./components/Header";
import LiveAlerts from "./components/LiveAlerts";
import DiffToggle from "./components/DiffToggle";
import FlameControls from "./components/FlameControls";
import SearchBar from "./components/SearchBar";
import ViewTabs from "./components/ViewTabs";
import AsyncFlame from "./components/AsyncFlame";
import LiveFlame from "./components/LiveFlame";
import HangViewer from "./components/HangViewer";
import ConnectionBadge from "./components/ConnectionBadge";
import ErrorBoundary from "./components/ErrorBoundary";
import { useTelemetry } from "./hooks/useTelemetry";
import { useWebSocket } from "./hooks/useWebSocket";
import { hasMatchingFrame } from "./utils/telemetrySchema";
import { downloadStandaloneHtmlReport } from "./utils/exportHtml";
import { FlameStoreProvider } from "./state/flameStore.jsx";
import { useFlameActions, useFlameState } from "./state/flameStoreContext.js";
import exportReportCss from "./styles/export.css?raw";
import "./styles/flame.css";

const SAMPLE_HANG_DUMPS = [
  {
    id: "hang-sample-1",
    type: "hang_dump",
    pid: 48210,
    reason: "Health-check timeout exceeded threshold",
    timestamp: "2026-12-27T11:00:00Z",
    thread_count: 1,
    async_task_count: 1,
    async_tasks: [
      {
        name: "Task-health_check_worker",
        cancelled: false,
        frames: [
          'File "simulator/routes/health.py", line 42, in health_check',
          "  await db_pool.acquire_with_timeout()",
          'File "simulator/db.py", line 88, in acquire_with_timeout',
          "  return await lock.wait()",
        ],
      },
    ],
    threads: [
      {
        thread_id: 0,
        name: "MainThread",
        daemon: false,
        frames: [
          'File "uvicorn/server.py", line 65, in run',
          "  asyncio.run(self.serve(sockets=sockets))",
        ],
      },
    ],
  },
];

const ACTION_BTN_BASE = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
  padding: "7px 14px",
  borderRadius: 8,
  fontSize: 13,
  fontWeight: 600,
  lineHeight: 1.2,
  cursor: "pointer",
  transition:
    "background-color 140ms ease, border-color 140ms ease, color 140ms ease",
};

const ACTION_BTN_STYLES = {
  secondary: {
    ...ACTION_BTN_BASE,
    background: "#f8fafc",
    color: "#0f172a",
    border: "1px solid #cbd5e1",
  },
  amber: {
    ...ACTION_BTN_BASE,
    background: "#fffbeb",
    color: "#92400e",
    border: "1px solid #fcd34d",
  },
  primary: {
    ...ACTION_BTN_BASE,
    background: "#0f172a",
    color: "#ffffff",
    border: "1px solid #0f172a",
  },
};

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
  const [searchMatches, setSearchMatches] = useState([]);
  const [activeSearchMatchIndex, setActiveSearchMatchIndex] = useState(0);
  const [stackView, setStackView] = useState("async");
  const [showLiveStream, setShowLiveStream] = useState(true);
  const [diffEnabled, setDiffEnabled] = useState(false);
  const [selectedAlertState, setSelectedAlertState] = useState(null);
  const [isExportingHtml, setIsExportingHtml] = useState(false);
  const flameGraphRef = useRef(null);

  const telemetry = useTelemetry();
  const {
    hydrateTelemetry,
    setUseMock,
    receiveHangDump,
    clearHangDumps,
  } = useFlameActions();
  const { pid, aggregates, alerts, hangDumps, status, useMock } = useFlameState();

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
    onHangDump: receiveHangDump,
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

  const safeSearchMatchIndex =
    searchMatches.length === 0
      ? 0
      : ((activeSearchMatchIndex % searchMatches.length) + searchMatches.length) %
        searchMatches.length;
  const activeSearchMatch =
    searchMatches.length > 0 ? searchMatches[safeSearchMatchIndex] : null;

  const handleSearchQueryChange = useCallback((nextQuery) => {
    setSearchQuery(nextQuery);
    setActiveSearchMatchIndex(0);
    if (!String(nextQuery ?? "").trim()) {
      setSearchMatches([]);
    }
  }, []);

  const handleSearchMatchesChange = useCallback((nextMatches) => {
    const normalized = Array.isArray(nextMatches) ? nextMatches : [];
    setSearchMatches(normalized);
    setActiveSearchMatchIndex((prev) =>
      normalized.length === 0 ? 0 : Math.min(prev, normalized.length - 1)
    );
  }, []);

  const handleSelectSearchMatch = useCallback((match, index) => {
    setActiveSearchMatchIndex(index);
    flameGraphRef.current?.zoomToMatch?.(match);
  }, []);

  const handleClearSearch = useCallback(() => {
    setSearchQuery("");
    setSearchMatches([]);
    setActiveSearchMatchIndex(0);
    flameGraphRef.current?.resetZoom?.();
  }, []);

  const handleResetZoom = useCallback(() => {
    flameGraphRef.current?.resetZoom?.();
    setSelectedAlertState(null);
    setActiveSearchMatchIndex(0);
  }, []);

  const handleSelectLiveFrame = (item) => {
    if (!item?.stack) return;
    const frameName = String(item.stack).split(";").pop() ?? "";
    setSearchQuery(frameName);
    setActiveSearchMatchIndex(0);
  };

  const handleLoadSampleHangDump = () => {
    receiveHangDump(SAMPLE_HANG_DUMPS[0]);
  };

  const handleExportHtml = useCallback(() => {
    setIsExportingHtml(true);
    try {
      const flameContainer =
        document.querySelector('[data-flamegraph-container="true"]') ??
        flameGraphRef.current?.containerEl ??
        document.querySelector(".d3-flame-graph") ??
        document.querySelector("[data-stack-view] svg") ??
        null;

      downloadStandaloneHtmlReport({
        pid: pid ?? "N/A",
        mode,
        stackView,
        source: useMock ? "mock" : "live",
        searchQuery,
        aggregates: visibleAggregates,
        alerts: alerts ?? [],
        hangDumps,
        flameContainer,
        embeddedCss: exportReportCss,
      });
    } finally {
      setIsExportingHtml(false);
    }
  }, [alerts, hangDumps, mode, pid, searchQuery, stackView, useMock, visibleAggregates]);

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

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            {!useMock ? (
              <button
                type="button"
                onClick={connectionState === "disconnected" ? connect : disconnect}
                style={ACTION_BTN_STYLES.secondary}
              >
                {connectionState === "disconnected" ? "Reconnect WS" : "Disconnect WS"}
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => setShowLiveStream((prev) => !prev)}
              aria-pressed={showLiveStream}
              style={ACTION_BTN_STYLES.secondary}
            >
              {showLiveStream ? "Hide Live Stream" : "Show Live Stream"}
            </button>
            <button
              type="button"
              onClick={handleLoadSampleHangDump}
              style={ACTION_BTN_STYLES.amber}
            >
              Load Sample Hang Dump
            </button>
            <button
              type="button"
              onClick={handleExportHtml}
              disabled={isExportingHtml}
              aria-busy={isExportingHtml}
              style={ACTION_BTN_STYLES.primary}
            >
              {isExportingHtml ? "Exporting..." : "Export HTML Report"}
            </button>
          </div>
        </div>
      </div>

      <FlameControls
        mode={mode}
        onModeChange={(nextMode) => {
          setMode(nextMode);
          setActiveSearchMatchIndex(0);
        }}
        searchQuery={searchQuery}
        onSearchChange={handleSearchQueryChange}
        useMock={useMock}
        onToggleMock={handleToggleMock}
        status={useMock ? status : connectionState}
        onResetZoom={handleResetZoom}
      />

      <div style={{ marginBottom: 14 }}>
        <SearchBar
          query={searchQuery}
          onQueryChange={handleSearchQueryChange}
          matches={searchMatches}
          activeMatchIndex={safeSearchMatchIndex}
          activeMatch={activeSearchMatch}
          onSelectMatch={handleSelectSearchMatch}
          onClear={handleClearSearch}
        />
      </div>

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
        onChangeView={(nextView) => {
          setStackView(nextView);
          setActiveSearchMatchIndex(0);
        }}
        asyncCount={asyncCount}
        threadCount={threadCount}
      />

      <ErrorBoundary
        label="FlameGraph Visualization"
        onReset={() => {
          flameGraphRef.current?.resetZoom?.();
          setSelectedAlertState(null);
          setActiveSearchMatchIndex(0);
        }}
      >
        <AsyncFlame
          ref={flameGraphRef}
          aggregates={visibleAggregates}
          mode={mode}
          stackView={stackView}
          searchQuery={searchQuery}
          activeSearchMatch={activeSearchMatch}
          onSearchMatchesChange={handleSearchMatchesChange}
          pid={pid}
          selectedAlert={effectiveSelectedAlert}
          onClearAlert={() => setSelectedAlertState(null)}
        />
      </ErrorBoundary>

      <ErrorBoundary
        label="Hung-Dump Viewer"
        onReset={clearHangDumps}
      >
        <HangViewer
          dumps={hangDumps}
          onClear={clearHangDumps}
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