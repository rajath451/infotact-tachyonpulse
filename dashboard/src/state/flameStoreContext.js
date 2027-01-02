import { createContext, useContext } from "react";

export const MAX_HISTORY = 30;
export const MAX_ALERTS = 100;
export const MAX_HANG_DUMPS = 25;
export const ALERT_DEDUPE_WINDOW_MS = 2000;

export const FLAME_ACTIONS = {
  HYDRATE_TELEMETRY: "HYDRATE_TELEMETRY",
  SET_STATUS: "SET_STATUS",
  SET_USE_MOCK: "SET_USE_MOCK",
  AGGREGATES_PATCH: "AGGREGATES_PATCH",
  FRAME_RECEIVED: "FRAME_RECEIVED",
  ALERT_RECEIVED: "ALERT_RECEIVED",
  CLEAR_ALERTS: "CLEAR_ALERTS",
  HANG_DUMP_RECEIVED: "HANG_DUMP_RECEIVED",
  CLEAR_HANG_DUMPS: "CLEAR_HANG_DUMPS",
  TOGGLE_DIFF_MODE: "TOGGLE_DIFF_MODE",
  RESET_STREAM: "RESET_STREAM",
};

export const initialFlameState = {
  pid: null,
  status: "idle",
  useMock: true,
  aggregates: [],
  previousAggregates: [],
  history: [],
  alerts: [],
  hangDumps: [],
  diffMode: false,
  lastSeq: 0,
  lastUpdatedAt: null,
};

export const FlameStateContext = createContext(null);
export const FlameDispatchContext = createContext(null);

function isFiniteSeq(seq) {
  return typeof seq === "number" && Number.isFinite(seq);
}

function isStaleSeq(incomingSeq, currentSeq, allowReset = false) {
  if (allowReset || !isFiniteSeq(incomingSeq) || currentSeq <= 0) return false;
  return incomingSeq <= currentSeq;
}

function getAggregateKey(entry, index) {
  if (entry?.id != null) return `id:${String(entry.id)}`;
  const stackOrName = entry?.stack ?? entry?.name ?? `idx:${index}`;
  return `${entry?.view_type ?? "async"}::${entry?.mode ?? "all"}::${stackOrName}`;
}

function normalizeAggregateEntry(entry) {
  if (!entry || typeof entry !== "object") return null;
  const rawValue = entry.value ?? entry.samples ?? entry.count ?? 0;
  const numericValue = Number(rawValue);
  return {
    ...entry,
    value: Number.isFinite(numericValue) ? numericValue : 0,
  };
}

function mergeAggregateList(prevList, incomingList, mode = "merge") {
  const safePrev = Array.isArray(prevList)
    ? prevList.map(normalizeAggregateEntry).filter(Boolean)
    : [];
  const safeIncoming = Array.isArray(incomingList)
    ? incomingList.map(normalizeAggregateEntry).filter(Boolean)
    : [];

  if (mode === "replace") {
    return safeIncoming;
  }

  const map = new Map();
  safePrev.forEach((item, idx) => {
    map.set(getAggregateKey(item, idx), item);
  });

  safeIncoming.forEach((item, idx) => {
    const key = getAggregateKey(item, idx);
    if (item?._deleted) {
      map.delete(key);
      return;
    }

    const existing = map.get(key);
    if (mode === "delta" && existing) {
      const nextValue = Math.max(
        0,
        (Number(existing.value) || 0) + (Number(item.value) || 0)
      );
      map.set(key, { ...existing, ...item, value: nextValue });
    } else {
      map.set(key, existing ? { ...existing, ...item } : item);
    }
  });

  return Array.from(map.values());
}

function normalizeAlert(rawAlert, fallbackPid = null, fallbackTimestamp = Date.now()) {
  if (!rawAlert) return null;
  const base =
    typeof rawAlert === "object"
      ? rawAlert.alert ?? rawAlert.payload ?? rawAlert
      : { message: String(rawAlert) };

  if (!base || typeof base !== "object") return null;

  const ts =
    typeof base.timestamp === "number" && Number.isFinite(base.timestamp)
      ? base.timestamp
      : fallbackTimestamp;

  return {
    ...base,
    id: base.id ?? null,
    pid: base.pid ?? fallbackPid,
    timestamp: ts,
  };
}

function getAlertKey(alert) {
  if (!alert || typeof alert !== "object") return null;
  if (alert.id != null) return `id:${String(alert.id)}`;
  const code = alert.code ?? alert.rule ?? alert.type ?? alert.message ?? "alert";
  const stack = alert.stack ?? alert.frame ?? "";
  const pid = alert.pid ?? "";
  const bucket = Math.floor((alert.timestamp ?? Date.now()) / ALERT_DEDUPE_WINDOW_MS);
  return `${pid}:${code}:${stack}:${bucket}`;
}

function mergeAlerts(existingAlerts = [], incomingAlerts = [], maxAlerts = MAX_ALERTS) {
  const seen = new Set();
  const merged = [];

  for (const alert of [...incomingAlerts, ...existingAlerts]) {
    if (!alert) continue;
    const key = getAlertKey(alert);
    if (key && seen.has(key)) continue;
    if (key) seen.add(key);
    merged.push(alert);
    if (merged.length >= maxAlerts) break;
  }

  return merged;
}

function normalizeHangDump(rawDump, fallbackPid = null, fallbackTimestamp = null) {
  if (!rawDump || typeof rawDump !== "object") return null;

  const envelopeTimestamp = rawDump.timestamp ?? fallbackTimestamp ?? null;
  const payload =
    rawDump.event === "hang_dump" && rawDump.data && typeof rawDump.data === "object"
      ? rawDump.data
      : rawDump.payload && typeof rawDump.payload === "object"
        ? rawDump.payload
        : rawDump;

  if (!payload || typeof payload !== "object") return null;

  const threads = Array.isArray(payload.threads) ? payload.threads : [];
  const asyncTasks = Array.isArray(payload.async_tasks) ? payload.async_tasks : [];
  const pid = payload.pid ?? rawDump.pid ?? fallbackPid ?? "N/A";
  const timestamp = payload.timestamp ?? payload.captured_at ?? envelopeTimestamp ?? null;
  const id = String(
    payload.dump_id ?? payload.id ?? rawDump.id ?? `${pid}-${timestamp ?? "snapshot"}`
  );

  return {
    ...payload,
    id,
    type: String(payload.type ?? "hang_dump"),
    pid,
    reason: String(payload.reason ?? "Health-check timeout"),
    timestamp,
    thread_count:
      typeof payload.thread_count === "number" ? payload.thread_count : threads.length,
    async_task_count:
      typeof payload.async_task_count === "number" ? payload.async_task_count : asyncTasks.length,
    threads,
    async_tasks: asyncTasks,
  };
}

function getHangDumpKey(dump) {
  if (!dump || typeof dump !== "object") return null;
  if (dump.id != null) return `id:${String(dump.id)}`;
  return `${dump.pid ?? "na"}:${dump.timestamp ?? ""}:${dump.reason ?? ""}`;
}

function mergeHangDumps(existingDumps = [], incomingDump, maxDumps = MAX_HANG_DUMPS) {
  if (!incomingDump) return existingDumps;
  const incomingKey = getHangDumpKey(incomingDump);
  const filteredExisting = incomingKey
    ? existingDumps.filter((d) => getHangDumpKey(d) !== incomingKey)
    : existingDumps;

  return [incomingDump, ...filteredExisting].slice(0, maxDumps);
}

function buildHistorySnapshot({ seq, timestamp, pid, aggregates, mode }) {
  return {
    seq,
    timestamp,
    pid,
    mode,
    aggregates,
  };
}

export function flameReducer(state, action) {
  switch (action.type) {
    case FLAME_ACTIONS.HYDRATE_TELEMETRY: {
      const payload = action.payload ?? {};
      const nextAggregates = Array.isArray(payload.aggregates)
        ? payload.aggregates.map(normalizeAggregateEntry).filter(Boolean)
        : state.aggregates;
      const nextSeq = isFiniteSeq(payload.seq) ? payload.seq : state.lastSeq + 1;
      const nextTimestamp = payload.timestamp ?? Date.now();
      const nextPid = payload.pid ?? state.pid;
      const nextAlerts = Array.isArray(payload.alerts)
        ? mergeAlerts(
            state.alerts,
            payload.alerts
              .map((a) => normalizeAlert(a, nextPid, nextTimestamp))
              .filter(Boolean)
          )
        : state.alerts;

      const snapshot = buildHistorySnapshot({
        seq: nextSeq,
        timestamp: nextTimestamp,
        pid: nextPid,
        aggregates: nextAggregates,
        mode: "hydrate",
      });

      return {
        ...state,
        pid: nextPid,
        status: payload.status ?? state.status,
        useMock: typeof payload.useMock === "boolean" ? payload.useMock : state.useMock,
        alerts: nextAlerts,
        previousAggregates: state.aggregates,
        aggregates: nextAggregates,
        history: [...state.history, snapshot].slice(-MAX_HISTORY),
        lastSeq: Math.max(state.lastSeq, nextSeq),
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.SET_STATUS:
      return { ...state, status: action.payload };

    case FLAME_ACTIONS.SET_USE_MOCK: {
      const nextUseMock = Boolean(action.payload);
      if (nextUseMock === state.useMock) {
        return state;
      }
      if (!nextUseMock) {
        return {
          ...initialFlameState,
          useMock: false,
          status: "connecting",
          diffMode: state.diffMode,
        };
      }
      return {
        ...state,
        useMock: true,
        status: "mock",
      };
    }

    case FLAME_ACTIONS.AGGREGATES_PATCH: {
      const {
        entries = [],
        mode = "merge",
        pid,
        seq,
        timestamp,
        allowReset = false,
      } = action.payload ?? {};

      if (isStaleSeq(seq, state.lastSeq, allowReset)) {
        return state;
      }

      const nextPid = pid ?? state.pid;
      const nextTimestamp = timestamp ?? Date.now();
      const hasEntries = Array.isArray(entries) && entries.length > 0;
      const nextAggregates =
        hasEntries || mode === "replace"
          ? mergeAggregateList(state.aggregates, entries, mode)
          : state.aggregates;
      const nextSeq = isFiniteSeq(seq) ? seq : state.lastSeq + 1;

      const snapshot = buildHistorySnapshot({
        seq: nextSeq,
        timestamp: nextTimestamp,
        pid: nextPid,
        aggregates: nextAggregates,
        mode: `patch:${mode}`,
      });

      return {
        ...state,
        pid: nextPid,
        previousAggregates:
          nextAggregates !== state.aggregates ? state.aggregates : state.previousAggregates,
        aggregates: nextAggregates,
        history: [...state.history, snapshot].slice(-MAX_HISTORY),
        lastSeq: Math.max(state.lastSeq, nextSeq),
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.FRAME_RECEIVED: {
      const frame = action.payload ?? {};
      const allowReset = Boolean(frame.reset);

      if (isStaleSeq(frame.seq, state.lastSeq, allowReset)) {
        return state;
      }

      const nextPid = frame.pid ?? state.pid;
      const nextTimestamp = frame.timestamp ?? Date.now();
      const nextSeq = isFiniteSeq(frame.seq) ? frame.seq : state.lastSeq + 1;

      const hasIncomingAggregates = Array.isArray(frame.aggregates);
      const shouldKeepExistingOnEmpty =
        hasIncomingAggregates &&
        frame.aggregates.length === 0 &&
        Boolean(frame.keepExisting ?? true) &&
        !allowReset &&
        state.aggregates.length > 0;

      const nextAggregates =
        hasIncomingAggregates && !shouldKeepExistingOnEmpty
          ? frame.aggregates.map(normalizeAggregateEntry).filter(Boolean)
          : state.aggregates;

      const normalizedFrameAlerts = Array.isArray(frame.alerts)
        ? frame.alerts
            .map((a) => normalizeAlert(a, nextPid, nextTimestamp))
            .filter(Boolean)
        : [];

      const nextAlerts =
        normalizedFrameAlerts.length > 0
          ? mergeAlerts(state.alerts, normalizedFrameAlerts)
          : state.alerts;

      const snapshot = buildHistorySnapshot({
        seq: nextSeq,
        timestamp: nextTimestamp,
        pid: nextPid,
        aggregates: nextAggregates,
        mode: "frame",
      });

      return {
        ...state,
        pid: nextPid,
        previousAggregates:
          nextAggregates !== state.aggregates ? state.aggregates : state.previousAggregates,
        aggregates: nextAggregates,
        alerts: nextAlerts,
        history: [...state.history, snapshot].slice(-MAX_HISTORY),
        lastSeq: Math.max(state.lastSeq, nextSeq),
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.ALERT_RECEIVED: {
      const normalized = normalizeAlert(action.payload, state.pid, Date.now());
      if (!normalized) return state;
      return {
        ...state,
        alerts: mergeAlerts(state.alerts, [normalized]),
      };
    }

    case FLAME_ACTIONS.CLEAR_ALERTS:
      return { ...state, alerts: [] };

    case FLAME_ACTIONS.HANG_DUMP_RECEIVED: {
      const normalized = normalizeHangDump(action.payload, state.pid, state.lastUpdatedAt);
      if (!normalized) return state;
      return {
        ...state,
        hangDumps: mergeHangDumps(state.hangDumps, normalized),
      };
    }

    case FLAME_ACTIONS.CLEAR_HANG_DUMPS:
      return { ...state, hangDumps: [] };

    case FLAME_ACTIONS.TOGGLE_DIFF_MODE:
      return {
        ...state,
        diffMode: typeof action.payload === "boolean" ? action.payload : !state.diffMode,
      };

    case FLAME_ACTIONS.RESET_STREAM:
      return {
        ...initialFlameState,
        useMock: state.useMock,
        diffMode: state.diffMode,
      };

    default:
      return state;
  }
}

export function useFlameState() {
  const ctx = useContext(FlameStateContext);
  if (!ctx) throw new Error("useFlameState must be used within FlameStoreProvider");
  return ctx;
}

export function useFlameActions() {
  const ctx = useContext(FlameDispatchContext);
  if (!ctx) throw new Error("useFlameActions must be used within FlameStoreProvider");
  return ctx;
}