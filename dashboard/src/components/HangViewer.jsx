import { useEffect, useMemo, useState } from "react";

function normalizeTimestamp(value) {
  if (!value) return "—";
  const date = typeof value === "number" ? new Date(value * (value < 1e12 ? 1000 : 1)) : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleTimeString([], { hour12: false, fractionalSecondDigits: 1 });
}

function normalizeEntries(rawList, fallbackKind) {
  if (!Array.isArray(rawList)) return [];
  return rawList.map((item, idx) => {
    if (typeof item === "string") {
      return {
        id: `${fallbackKind}-${idx}`,
        kind: fallbackKind,
        name: `${fallbackKind === "coroutine" ? "Task" : "Thread"}-${idx + 1}`,
        state: "hung",
        waitMs: null,
        frames: item.split(/\r?\n/).filter(Boolean),
        raw: item,
      };
    }

    const obj = item && typeof item === "object" ? item : {};
    const framesSource =
      obj.frames ??
      obj.stack_frames ??
      obj.traceback ??
      obj.stack ??
      [];

    const frames = Array.isArray(framesSource)
      ? framesSource.map((f) => (typeof f === "string" ? f : JSON.stringify(f)))
      : String(framesSource)
          .split(/\r?\n/)
          .map((line) => line.trimEnd())
          .filter(Boolean);

    const rawText =
      typeof obj.raw === "string"
        ? obj.raw
        : frames.length > 0
          ? frames.join("\n")
          : JSON.stringify(obj, null, 2);

    return {
      id: String(obj.id ?? obj.thread_id ?? obj.task_id ?? `${fallbackKind}-${idx}`),
      kind: obj.kind === "coroutine" || obj.kind === "thread" ? obj.kind : fallbackKind,
      name: String(
        obj.name ??
          obj.thread_name ??
          obj.coro_name ??
          obj.task_name ??
          `${fallbackKind === "coroutine" ? "Coroutine" : "Thread"}-${idx + 1}`
      ),
      state: String(obj.state ?? obj.status ?? "blocked"),
      waitMs:
        typeof obj.blocked_ms === "number"
          ? obj.blocked_ms
          : typeof obj.wait_ms === "number"
            ? obj.wait_ms
            : null,
      frames,
      raw: rawText,
    };
  });
}

function normalizeDumps(input) {
  if (!input) return [];
  const list = Array.isArray(input) ? input : [input];

  return list
    .map((dump, idx) => {
      if (!dump || typeof dump !== "object") return null;

      const payload = dump.payload && typeof dump.payload === "object" ? dump.payload : dump;
      const threads = normalizeEntries(
        payload.threads ?? payload.os_threads ?? payload.thread_dumps,
        "thread"
      );
      const coroutines = normalizeEntries(
        payload.coroutines ?? payload.asyncio_tasks ?? payload.tasks ?? payload.async_dumps,
        "coroutine"
      );

      const fallbackTrace =
        payload.traceback ?? payload.stack ?? payload.summary ?? "";
      const entries =
        threads.length > 0 || coroutines.length > 0
          ? [...coroutines, ...threads]
          : fallbackTrace
            ? normalizeEntries([fallbackTrace], "coroutine")
            : [];

      return {
        id: String(payload.dump_id ?? payload.id ?? dump.id ?? `hang-${idx}`),
        pid: payload.pid ?? dump.pid ?? "N/A",
        endpoint: String(payload.endpoint ?? payload.route ?? "/health"),
        reason: String(payload.reason ?? payload.error ?? "Health-check timeout"),
        capturedAt: payload.captured_at ?? payload.timestamp ?? dump.timestamp ?? null,
        timeoutMs:
          typeof payload.timeout_ms === "number" ? payload.timeout_ms : null,
        entries,
      };
    })
    .filter(Boolean);
}

export default function HangViewer({
  dumps = [],
  selectedDumpId = null,
  onSelectDump,
  onClear,
}) {
  const normalizedDumps = useMemo(() => normalizeDumps(dumps), [dumps]);

  const [internalSelectedId, setInternalSelectedId] = useState(null);
  const [kindFilter, setKindFilter] = useState("all"); // all | coroutine | thread
  const [frameFilter, setFrameFilter] = useState("");
  const [copiedId, setCopiedId] = useState(null);

  const activeDumpId = selectedDumpId ?? internalSelectedId ?? normalizedDumps[0]?.id ?? null;
  const activeDump =
    normalizedDumps.find((d) => d.id === activeDumpId) ?? normalizedDumps[0] ?? null;

  useEffect(() => {
    if (!copiedId) return;
    const timer = window.setTimeout(() => setCopiedId(null), 1800);
    return () => window.clearTimeout(timer);
  }, [copiedId]);

  const handleSelectDump = (dumpId) => {
    setInternalSelectedId(dumpId);
    onSelectDump?.(dumpId);
  };

  const filteredEntries = useMemo(() => {
    if (!activeDump) return [];
    const needle = frameFilter.trim().toLowerCase();

    return activeDump.entries.filter((entry) => {
      if (kindFilter !== "all" && entry.kind !== kindFilter) return false;
      if (!needle) return true;
      return (
        entry.name.toLowerCase().includes(needle) ||
        entry.state.toLowerCase().includes(needle) ||
        entry.raw.toLowerCase().includes(needle)
      );
    });
  }, [activeDump, kindFilter, frameFilter]);

  const handleCopyDump = async (dump) => {
    if (!dump) return;
    const text = [
      `# Hang Dump: ${dump.id} (PID ${dump.pid})`,
      `Endpoint: ${dump.endpoint} | Reason: ${dump.reason}`,
      `Captured: ${normalizeTimestamp(dump.capturedAt)}`,
      "",
      ...dump.entries.flatMap((e) => [
        `[${e.kind.toUpperCase()}] ${e.name} (${e.state}${e.waitMs != null ? `, ${e.waitMs}ms` : ""})`,
        e.raw,
        "",
      ]),
    ].join("\n");

    try {
      await navigator.clipboard?.writeText(text);
      setCopiedId(dump.id);
    } catch {
      setCopiedId("error");
    }
  };

  const handleDownloadJson = (dump) => {
    if (!dump) return;
    const blob = new Blob([JSON.stringify(dump, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${dump.id}-hang-dump.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="tp-hang-viewer" aria-label="Hung-Process Snapshot Viewer">
      <div className="tp-hang-viewer__header">
        <div>
          <h2 className="tp-hang-viewer__title">Hung-Dump Viewer</h2>
          <p className="tp-hang-viewer__subtitle">
            One-shot asyncio coroutine and OS thread tracebacks captured on health-check timeouts.
          </p>
        </div>

        <div className="tp-hang-viewer__actions">
          {activeDump && (
            <>
              <button
                type="button"
                className="tp-searchbar__btn"
                onClick={() => handleCopyDump(activeDump)}
              >
                {copiedId === activeDump.id
                  ? "Copied"
                  : copiedId === "error"
                    ? "Copy Failed"
                    : "Copy Traceback"}
              </button>
              <button
                type="button"
                className="tp-searchbar__btn"
                onClick={() => handleDownloadJson(activeDump)}
              >
                Export JSON
              </button>
            </>
          )}
          {typeof onClear === "function" && normalizedDumps.length > 0 && (
            <button
              type="button"
              className="tp-searchbar__btn tp-searchbar__btn--ghost"
              onClick={onClear}
            >
              Clear Dumps
            </button>
          )}
        </div>
      </div>

      {normalizedDumps.length === 0 ? (
        <div className="tp-hang-viewer__empty">
          No hang-dump snapshots captured yet. Trigger a timeout via{" "}
          <code>/health?hang=true</code> or load a fixture dump to inspect tracebacks.
        </div>
      ) : (
        <>
          <div className="tp-hang-viewer__tabs" role="tablist" aria-label="Captured hang dumps">
            {normalizedDumps.map((dump) => {
              const isSelected = activeDump?.id === dump.id;
              return (
                <button
                  key={dump.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`tp-hang-viewer__tab ${isSelected ? "is-active" : ""}`}
                  onClick={() => handleSelectDump(dump.id)}
                >
                  <span>PID {dump.pid}</span>
                  <span className="tp-hang-viewer__tab-meta">
                    {dump.endpoint} · {normalizeTimestamp(dump.capturedAt)}
                  </span>
                </button>
              );
            })}
          </div>

          {activeDump && (
            <div className="tp-hang-viewer__body">
              <div className="tp-hang-viewer__meta">
                <span>
                  <strong>Reason:</strong> {activeDump.reason}
                </span>
                {activeDump.timeoutMs != null && (
                  <span>
                    <strong>Threshold:</strong> {activeDump.timeoutMs} ms
                  </span>
                )}
                <span>
                  <strong>Entries:</strong> {filteredEntries.length} / {activeDump.entries.length}
                </span>
              </div>

              <div className="tp-hang-viewer__filters">
                <div className="tp-searchbar__controls" role="group" aria-label="Filter by stack kind">
                  {["all", "coroutine", "thread"].map((kind) => (
                    <button
                      key={kind}
                      type="button"
                      className="tp-searchbar__btn"
                      aria-pressed={kindFilter === kind}
                      onClick={() => setKindFilter(kind)}
                    >
                      {kind === "all" ? "All" : kind === "coroutine" ? "Coroutines" : "OS Threads"}
                    </button>
                  ))}
                </div>

                <input
                  type="search"
                  className="tp-hang-viewer__filter-input"
                  value={frameFilter}
                  placeholder="Filter traceback frames or task names..."
                  aria-label="Filter traceback frames"
                  onChange={(e) => setFrameFilter(e.target.value)}
                />
              </div>

              {filteredEntries.length === 0 ? (
                <p className="tp-hang-viewer__empty">
                  No traceback entries match the current filter.
                </p>
              ) : (
                <div className="tp-hang-viewer__list">
                  {filteredEntries.map((entry) => (
                    <details key={entry.id} className="tp-hang-entry" open>
                      <summary className="tp-hang-entry__summary">
                        <span className={`tp-hang-badge tp-hang-badge--${entry.kind}`}>
                          {entry.kind}
                        </span>
                        <strong className="tp-hang-entry__name">{entry.name}</strong>
                        <span className="tp-hang-entry__state">{entry.state}</span>
                        {entry.waitMs != null && (
                          <span className="tp-hang-entry__wait">{entry.waitMs} ms</span>
                        )}
                      </summary>
                      <pre className="tp-hang-entry__trace">
                        <code>{entry.raw}</code>
                      </pre>
                    </details>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}