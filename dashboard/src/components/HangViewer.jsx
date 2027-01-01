import { useEffect, useMemo, useState } from "react";

function normalizeTimestamp(value) {
  if (!value) return "—";
  const date = typeof value === "number" ? new Date(value * (value < 1e12 ? 1000 : 1)) : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleTimeString([], { hour12: false, fractionalSecondDigits: 1 });
}

function normalizeFrames(framesSource) {
  if (Array.isArray(framesSource)) {
    return framesSource.map((f) => (typeof f === "string" ? f : JSON.stringify(f)));
  }
  return String(framesSource ?? "")
    .split(/\r?\n/)
    .map((line) => line.trimEnd())
    .filter(Boolean);
}

function normalizeSchemaThreads(threads) {
  if (!Array.isArray(threads)) return [];
  return threads.map((t, idx) => {
    const obj = t && typeof t === "object" ? t : {};
    const frames = normalizeFrames(obj.frames);
    const daemonLabel =
      typeof obj.daemon === "boolean" ? (obj.daemon ? "daemon" : "non-daemon") : "thread";
    const threadId = obj.thread_id ?? idx;

    return {
      id: `thread-${threadId}-${idx}`,
      kind: "thread",
      name: obj.name ? `${obj.name} (#${threadId})` : `Thread #${threadId}`,
      state: daemonLabel,
      waitMs: null,
      frames,
      raw: frames.join("\n"),
    };
  });
}

function normalizeSchemaAsyncTasks(tasks) {
  if (!Array.isArray(tasks)) return [];
  return tasks.map((task, idx) => {
    const obj = task && typeof task === "object" ? task : {};
    const frames = normalizeFrames(obj.frames);

    return {
      id: `task-${obj.name ?? idx}-${idx}`,
      kind: "coroutine",
      name: String(obj.name ?? `Task-${idx + 1}`),
      state: obj.cancelled ? "cancelled" : "active",
      waitMs: null,
      frames,
      raw: frames.join("\n"),
    };
  });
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

    const frames = normalizeFrames(framesSource);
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

      const payload =
        dump.event === "hang_dump" && dump.data && typeof dump.data === "object"
          ? dump.data
          : dump.payload && typeof dump.payload === "object"
            ? dump.payload
            : dump;

      const hasSchemaArrays =
        Array.isArray(payload.threads) || Array.isArray(payload.async_tasks);

      const schemaThreads = normalizeSchemaThreads(payload.threads);
      const schemaTasks = normalizeSchemaAsyncTasks(payload.async_tasks);

      const legacyThreads = normalizeEntries(
        payload.os_threads ?? payload.thread_dumps,
        "thread"
      );
      const legacyCoroutines = normalizeEntries(
        payload.coroutines ?? payload.tasks ?? payload.async_dumps,
        "coroutine"
      );

      const fallbackTrace =
        payload.traceback ?? payload.stack ?? payload.summary ?? "";

      const entries = hasSchemaArrays
        ? [...schemaTasks, ...schemaThreads]
        : legacyThreads.length > 0 || legacyCoroutines.length > 0
          ? [...legacyCoroutines, ...legacyThreads]
          : fallbackTrace
            ? normalizeEntries([fallbackTrace], "coroutine")
            : [];

      const dumpId = String(
        payload.dump_id ??
          payload.id ??
          dump.id ??
          `${payload.pid ?? "hang"}-${payload.timestamp ?? idx}`
      );

      return {
        id: dumpId,
        type: String(payload.type ?? "hang_dump"),
        pid: payload.pid ?? dump.pid ?? "N/A",
        endpoint: String(payload.endpoint ?? payload.route ?? payload.type ?? "hang_dump"),
        reason: String(payload.reason ?? payload.error ?? "Health-check timeout"),
        capturedAt: payload.timestamp ?? payload.captured_at ?? dump.timestamp ?? null,
        threadCount:
          typeof payload.thread_count === "number"
            ? payload.thread_count
            : hasSchemaArrays
              ? schemaThreads.length
              : legacyThreads.length,
        asyncTaskCount:
          typeof payload.async_task_count === "number"
            ? payload.async_task_count
            : hasSchemaArrays
              ? schemaTasks.length
              : legacyCoroutines.length,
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
      `Type: ${dump.type} | Reason: ${dump.reason}`,
      `Threads: ${dump.threadCount} | Async Tasks: ${dump.asyncTaskCount}`,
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
            One-shot asyncio task and OS thread tracebacks captured on health-check timeouts.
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
                <span>
                  <strong>Async Tasks:</strong> {activeDump.asyncTaskCount}
                </span>
                <span>
                  <strong>OS Threads:</strong> {activeDump.threadCount}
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
                      {kind === "all" ? "All" : kind === "coroutine" ? "Async Tasks" : "OS Threads"}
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
                          {entry.kind === "coroutine" ? "async_task" : "thread"}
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