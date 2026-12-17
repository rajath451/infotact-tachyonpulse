const VALID_MODES = new Set(["all", "cpu", "wall", "gil", "exception"]);
const VALID_VIEWS = new Set(["async", "thread"]);
const VALID_SEVERITIES = new Set(["critical", "warning"]);

function inferViewType(entry) {
  if (VALID_VIEWS.has(entry?.view_type)) {
    return entry.view_type;
  }
  const stackText = String(entry?.stack ?? "");
  if (/\bThread-|MainThread|threading\.Thread|ThreadPoolExecutor\b/i.test(stackText)) {
    return "thread";
  }
  return "async";
}

export function normalizeAggregate(raw, index) {
  const rawStack = raw?.stack ?? raw?.frames ?? raw?.callstack ?? raw?.path ?? "";
  const stack =
    typeof rawStack === "string"
      ? rawStack.trim()
      : Array.isArray(rawStack)
        ? rawStack.map(String).filter(Boolean).join(";")
        : "";

  const count = Number(
    raw?.count ??
      raw?.samples ??
      raw?.sample_count ??
      raw?.value ??
      raw?.hits ??
      raw?.weight ??
      0
  );
  const mode = VALID_MODES.has(raw?.mode) ? raw.mode : "cpu";
  const view_type = inferViewType({ ...raw, stack });

  return {
    id: raw?.id ?? `agg-${index}`,
    stack,
    count: Number.isFinite(count) && count >= 0 ? count : 0,
    mode,
    view_type,
  };
}

export function normalizeAlert(raw, index) {
  const rawStack = raw?.stack ?? raw?.frames ?? raw?.callstack ?? "";
  const stack =
    typeof rawStack === "string"
      ? rawStack.trim()
      : Array.isArray(rawStack)
        ? rawStack.map(String).filter(Boolean).join(";")
        : "";

  const frames = stack
    ? stack
        .split(";")
        .map((f) => f.trim())
        .filter(Boolean)
    : [];

  const culprit =
    raw?.culprit ||
    raw?.culprit_frame ||
    (frames.length > 0 ? frames[frames.length - 1] : "unknown_culprit");

  const duration_ms = Number(raw?.duration_ms ?? raw?.blocked_ms ?? raw?.duration ?? 0);
  const threshold_ms = Number(raw?.threshold_ms ?? raw?.threshold ?? 20);
  const severity = VALID_SEVERITIES.has(raw?.severity)
    ? raw.severity
    : duration_ms >= 50
      ? "critical"
      : "warning";

  return {
    id: raw?.id ?? `alert-${index}`,
    timestamp: raw?.timestamp ?? "",
    severity,
    coroutine: raw?.coroutine || raw?.task || "unknown_coroutine",
    culprit,
    duration_ms: Number.isFinite(duration_ms) ? duration_ms : 0,
    threshold_ms: Number.isFinite(threshold_ms) ? threshold_ms : 20,
    message: raw?.message || "Event-loop block threshold exceeded.",
    stack,
  };
}

/**
 * Validates and normalizes a telemetry payload (such as flameData.json,
 * week2_capture.json, or a live WebSocket snapshot).
 */
export function validateAndNormalizeTelemetry(payload, sourceName = "snapshot") {
  const issues = [];

  if (!payload || typeof payload !== "object") {
    issues.push(`${sourceName}: payload is not an object.`);
    return {
      pid: null,
      aggregates: [],
      alerts: [],
      issues,
      isValid: false,
    };
  }

  const rawPid = payload?.metadata?.pid ?? payload?.pid ?? null;
  const pid =
    rawPid !== null && rawPid !== undefined && String(rawPid).trim() !== ""
      ? rawPid
      : null;
  if (pid === null) {
    issues.push(`${sourceName}: missing pid in metadata.pid or pid.`);
  }

  const rawAggregates = Array.isArray(payload?.stack_aggregates)
    ? payload.stack_aggregates
    : Array.isArray(payload?.aggregates)
      ? payload.aggregates
      : null;

  if (!rawAggregates) {
    issues.push(`${sourceName}: missing stack_aggregates (or aggregates) array.`);
  }

  const rawAlerts = Array.isArray(payload?.alerts)
    ? payload.alerts
    : Array.isArray(payload?.blocker_alerts)
      ? payload.blocker_alerts
      : null;

  if (!rawAlerts) {
    issues.push(`${sourceName}: missing alerts (or blocker_alerts) array.`);
  }

  const aggregates = (rawAggregates ?? [])
    .map((item, idx) => normalizeAggregate(item, idx))
    .filter((item) => item.stack.length > 0 && item.count > 0);

  if ((rawAggregates ?? []).length > 0 && aggregates.length === 0) {
    issues.push(
      `${sourceName}: all stack_aggregates entries had empty stack or non-positive count.`
    );
  }

  const alerts = (rawAlerts ?? []).map((item, idx) => normalizeAlert(item, idx));

  return {
    pid,
    aggregates,
    alerts,
    issues,
    isValid: issues.length === 0,
  };
}