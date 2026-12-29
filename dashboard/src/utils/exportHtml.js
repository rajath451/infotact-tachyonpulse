function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeStyleText(cssText) {
  return String(cssText ?? "").replace(/<\/style/gi, "<\\/style");
}

function formatTimestamp(isoString) {
  const date = isoString ? new Date(isoString) : new Date();
  if (Number.isNaN(date.getTime())) return String(isoString ?? "N/A");
  return date.toISOString();
}

function extractFlamegraphSvg(container) {
  if (!container) return "";
  const svg =
    container instanceof SVGElement
      ? container
      : container.querySelector?.("svg");
  if (!svg) return "";

  const clone = svg.cloneNode(true);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  if (!clone.getAttribute("viewBox")) {
    const rect = svg.getBoundingClientRect?.();
    const width = Number(svg.getAttribute("width")) || rect?.width || 960;
    const height = Number(svg.getAttribute("height")) || rect?.height || 420;
    clone.setAttribute("viewBox", `0 0 ${Math.max(width, 320)} ${Math.max(height, 160)}`);
  }
  clone.removeAttribute("width");
  clone.removeAttribute("height");
  clone.style.width = "100%";
  clone.style.height = "auto";
  clone.style.maxWidth = "100%";
  return clone.outerHTML;
}

function normalizeAlerts(alerts) {
  if (!Array.isArray(alerts)) return [];
  return alerts.map((alert, index) => {
    const obj = alert && typeof alert === "object" ? alert : { message: String(alert) };
    return {
      index: index + 1,
      severity: String(obj.severity ?? obj.level ?? "warning").toLowerCase(),
      culprit: String(obj.culprit ?? obj.frame ?? obj.target_frame ?? obj.coroutine ?? "unknown"),
      durationMs:
        typeof obj.duration_ms === "number"
          ? `${obj.duration_ms} ms`
          : typeof obj.blocked_ms === "number"
            ? `${obj.blocked_ms} ms`
            : "—",
      message: String(obj.message ?? obj.reason ?? obj.summary ?? ""),
      timestamp: formatTimestamp(obj.timestamp ?? obj.captured_at),
    };
  });
}

function formatTrace(source) {
  if (Array.isArray(source)) {
    return source.map((item) => (typeof item === "string" ? item : JSON.stringify(item))).join("\n");
  }
  return String(source ?? "");
}

function normalizeHangDumps(dumps) {
  if (!Array.isArray(dumps)) return [];
  return dumps.map((dump, index) => {
    const obj = dump && typeof dump === "object" ? dump : {};
    const payload =
      obj.event === "hang_dump" && obj.data && typeof obj.data === "object"
        ? obj.data
        : obj.payload && typeof obj.payload === "object"
          ? obj.payload
          : obj;

    const threads = Array.isArray(payload.threads) ? payload.threads : [];
    const asyncTasks = Array.isArray(payload.async_tasks)
      ? payload.async_tasks
      : Array.isArray(payload.coroutines)
        ? payload.coroutines
        : [];
    const hasSchemaArrays = Array.isArray(payload.threads) || Array.isArray(payload.async_tasks);

    const schemaEntries = [
      ...asyncTasks.map((task, tIdx) => ({
        name: `[ASYNC${task?.cancelled ? " · CANCELLED" : ""}] ${task?.name ?? `Task-${tIdx + 1}`}`,
        trace: formatTrace(task?.frames ?? task?.traceback ?? task?.stack ?? task?.raw),
      })),
      ...threads.map((thread, thIdx) => {
        const threadId = thread?.thread_id ?? thIdx;
        const daemonTag =
          typeof thread?.daemon === "boolean" ? (thread.daemon ? " · daemon" : " · non-daemon") : "";
        return {
          name: `[THREAD #${threadId}${daemonTag}] ${thread?.name ?? "Thread"}`,
          trace: formatTrace(thread?.frames ?? thread?.traceback ?? thread?.stack ?? thread?.raw),
        };
      }),
    ];

    const legacyEntries = hasSchemaArrays
      ? []
      : [...asyncTasks, ...threads].map((entry, eIdx) => {
          if (typeof entry === "string") {
            return { name: `Trace-${eIdx + 1}`, trace: entry };
          }
          const traceSource =
            entry?.traceback ?? entry?.frames ?? entry?.stack ?? entry?.raw ?? "";
          return {
            name: String(entry?.name ?? entry?.thread_name ?? entry?.task_name ?? `Entry-${eIdx + 1}`),
            trace: formatTrace(traceSource),
          };
        });

    const entries = hasSchemaArrays ? schemaEntries : legacyEntries;

    return {
      id: String(payload.dump_id ?? payload.id ?? obj.id ?? `hang-${index + 1}`),
      type: String(payload.type ?? "hang_dump"),
      pid: String(payload.pid ?? obj.pid ?? "N/A"),
      endpoint: String(payload.endpoint ?? payload.route ?? payload.type ?? "hang_dump"),
      reason: String(payload.reason ?? payload.error ?? "Health-check timeout"),
      capturedAt: formatTimestamp(payload.timestamp ?? payload.captured_at ?? obj.timestamp),
      threadCount:
        typeof payload.thread_count === "number" ? payload.thread_count : threads.length,
      asyncTaskCount:
        typeof payload.async_task_count === "number" ? payload.async_task_count : asyncTasks.length,
      entries,
    };
  });
}

function buildFallbackStyles() {
  return `
    body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 24px; background: #f8fafc; color: #0f172a; }
    .tp-report { max-width: 1120px; margin: 0 auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 24px; }
    .tp-report__header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding-bottom: 16px; margin-bottom: 20px; }
    .tp-report__meta { display: flex; flex-wrap: wrap; gap: 8px; font-size: 12px; color: #334155; }
    .tp-report__pill { padding: 4px 8px; border-radius: 999px; background: #f1f5f9; border: 1px solid #cbd5e1; }
    .tp-report__section { margin-top: 24px; }
    .tp-report__flame { border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; background: #ffffff; overflow-x: auto; }
    .tp-report__table { width: 100%; border-collapse: collapse; font-size: 13px; }
    .tp-report__table th, .tp-report__table td { border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; vertical-align: top; }
    .tp-report__table th { background: #f8fafc; }
    .tp-report__trace { background: #0f172a; color: #e2e8f0; padding: 10px 12px; border-radius: 6px; font-size: 12px; overflow-x: auto; white-space: pre-wrap; }
    .tp-report__empty { color: #64748b; font-size: 13px; }
  `;
}

/**
 * Builds a standalone offline HTML report string containing the flamegraph SVG,
 * active alerts, hang dumps, and aggregate summary JSON.
 */
export function buildStandaloneHtmlReport({
  pid = "N/A",
  mode = "all",
  stackView = "async",
  source = "mock",
  searchQuery = "",
  aggregates = [],
  alerts = [],
  hangDumps = [],
  flameContainer = null,
  embeddedCss = "",
  generatedAt = new Date().toISOString(),
} = {}) {
  const svgMarkup = extractFlamegraphSvg(flameContainer);
  const normalizedAlerts = normalizeAlerts(alerts);
  const normalizedDumps = normalizeHangDumps(hangDumps);
  const safeAggregates = Array.isArray(aggregates) ? aggregates : [];
  const totalSamples = safeAggregates.reduce(
    (sum, item) => sum + (Number(item?.samples ?? item?.count ?? item?.value) || 0),
    0
  );

  const safeJsonPayload = JSON.stringify({
    generatedAt: formatTimestamp(generatedAt),
    pid,
    mode,
    stackView,
    source,
    searchQuery,
    aggregateCount: safeAggregates.length,
    totalSamples,
    alertCount: normalizedAlerts.length,
    hangDumpCount: normalizedDumps.length,
  }).replace(/</g, "\\u003c");

  const alertRows =
    normalizedAlerts.length === 0
      ? `<tr><td colspan="5" class="tp-report__empty">No blocker alerts captured in this snapshot.</td></tr>`
      : normalizedAlerts
          .map(
            (a) => `
              <tr>
                <td>#${a.index}</td>
                <td>${escapeHtml(a.severity)}</td>
                <td><code>${escapeHtml(a.culprit)}</code></td>
                <td>${escapeHtml(a.durationMs)}</td>
                <td>${escapeHtml(a.message)}<br /><small>${escapeHtml(a.timestamp)}</small></td>
              </tr>
            `
          )
          .join("");

  const hangSections =
    normalizedDumps.length === 0
      ? `<p class="tp-report__empty">No hung-process snapshots attached.</p>`
      : normalizedDumps
          .map(
            (dump) => `
              <article class="tp-report__dump">
                <h3>Dump ${escapeHtml(dump.id)} · PID ${escapeHtml(dump.pid)} (${escapeHtml(dump.endpoint)})</h3>
                <p><strong>Reason:</strong> ${escapeHtml(dump.reason)} · <strong>Async Tasks:</strong> ${escapeHtml(dump.asyncTaskCount)} · <strong>OS Threads:</strong> ${escapeHtml(dump.threadCount)} · <strong>Captured:</strong> ${escapeHtml(dump.capturedAt)}</p>
                ${
                  dump.entries.length === 0
                    ? `<p class="tp-report__empty">No trace entries.</p>`
                    : dump.entries
                        .map(
                          (entry) => `
                            <details open>
                              <summary>${escapeHtml(entry.name)}</summary>
                              <pre class="tp-report__trace"><code>${escapeHtml(entry.trace)}</code></pre>
                            </details>
                          `
                        )
                        .join("")
                }
              </article>
            `
          )
          .join("");

  const rawStyles =
    typeof embeddedCss === "string" && embeddedCss.trim()
      ? embeddedCss
      : buildFallbackStyles();
  const styles = sanitizeStyleText(rawStyles);

  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>TachyonPulse Report — PID ${escapeHtml(pid)}</title>
  <style>${styles}</style>
</head>
<body>
  <main class="tp-report">
    <header class="tp-report__header">
      <div>
        <h1>TachyonPulse Telemetry Report</h1>
        <p class="tp-report__empty">Standalone offline snapshot (FR-07)</p>
      </div>
      <div class="tp-report__meta">
        <span class="tp-report__pill">PID: ${escapeHtml(pid)}</span>
        <span class="tp-report__pill">View: ${escapeHtml(stackView)}</span>
        <span class="tp-report__pill">Mode: ${escapeHtml(mode)}</span>
        <span class="tp-report__pill">Source: ${escapeHtml(source)}</span>
        <span class="tp-report__pill">Samples: ${totalSamples}</span>
        <span class="tp-report__pill">Generated: ${escapeHtml(formatTimestamp(generatedAt))}</span>
      </div>
    </header>

    <section class="tp-report__section">
      <h2>FlameGraph Snapshot</h2>
      ${
        searchQuery
          ? `<p class="tp-report__empty">Active search filter: <code>${escapeHtml(searchQuery)}</code></p>`
          : ""
      }
      <div class="tp-report__flame">
        ${
          svgMarkup ||
          `<p class="tp-report__empty">FlameGraph SVG unavailable in current view (aggregates: ${safeAggregates.length}).</p>`
        }
      </div>
    </section>

    <section class="tp-report__section">
      <h2>Event-Loop Blocker Alerts (${normalizedAlerts.length})</h2>
      <table class="tp-report__table">
        <thead>
          <tr>
            <th>#</th>
            <th>Severity</th>
            <th>Culprit Frame</th>
            <th>Duration</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>${alertRows}</tbody>
      </table>
    </section>

    <section class="tp-report__section">
      <h2>Hung-Process Snapshots (${normalizedDumps.length})</h2>
      ${hangSections}
    </section>
  </main>
  <script type="application/json" id="tachyonpulse-report-meta">${safeJsonPayload}</script>
</body>
</html>`;
}

/**
 * Triggers a browser download of the standalone HTML report and returns the HTML string.
 */
export function downloadStandaloneHtmlReport(options = {}) {
  const html = buildStandaloneHtmlReport(options);
  const pidPart = String(options.pid ?? "snapshot").replace(/[^a-zA-Z0-9_-]/g, "_");
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const filename = options.filename || `tachyonpulse-report-${pidPart}-${stamp}.html`;

  if (typeof document !== "undefined" && typeof URL !== "undefined") {
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return { html, filename };
}