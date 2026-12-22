import { createContext, useContext, useMemo, useReducer } from "react";

const MAX_HISTORY = 30;
const MAX_ALERTS = 100;

export const FLAME_ACTIONS = {
  HYDRATE_TELEMETRY: "HYDRATE_TELEMETRY",
  SET_STATUS: "SET_STATUS",
  SET_USE_MOCK: "SET_USE_MOCK",
  AGGREGATES_PATCH: "AGGREGATES_PATCH",
  FRAME_RECEIVED: "FRAME_RECEIVED",
  ALERT_RECEIVED: "ALERT_RECEIVED",
  CLEAR_ALERTS: "CLEAR_ALERTS",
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
  diffMode: false,
  lastSeq: 0,
  lastUpdatedAt: null,
};

function getAggregateKey(entry, index) {
  if (entry?.id != null) return String(entry.id);
  return `${entry?.view_type ?? "async"}::${entry?.mode ?? "all"}::${entry?.stack ?? index}`;
}

function mergeAggregateList(prevList, incomingList, mode = "replace") {
  if (mode === "replace") return incomingList ?? [];

  const map = new Map();
  (prevList ?? []).forEach((item, idx) => {
    map.set(getAggregateKey(item, idx), item);
  });

  (incomingList ?? []).forEach((item, idx) => {
    const key = getAggregateKey(item, idx);
    if (item?._deleted) {
      map.delete(key);
    } else {
      const existing = map.get(key);
      map.set(key, existing ? { ...existing, ...item } : item);
    }
  });

  return Array.from(map.values());
}

export function flameReducer(state, action) {
  switch (action.type) {
    case FLAME_ACTIONS.HYDRATE_TELEMETRY: {
      const payload = action.payload ?? {};
      const nextAggregates = payload.aggregates ?? state.aggregates;
      const nextSeq = state.lastSeq + 1;
      const nextTimestamp = payload.timestamp ?? Date.now();
      const snapshot = {
        seq: nextSeq,
        timestamp: nextTimestamp,
        pid: payload.pid ?? state.pid,
        aggregates: nextAggregates,
      };

      return {
        ...state,
        pid: payload.pid ?? state.pid,
        status: payload.status ?? state.status,
        useMock: typeof payload.useMock === "boolean" ? payload.useMock : state.useMock,
        alerts: payload.alerts ?? state.alerts,
        previousAggregates: state.aggregates,
        aggregates: nextAggregates,
        history: [...state.history, snapshot].slice(-MAX_HISTORY),
        lastSeq: nextSeq,
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.SET_STATUS:
      return { ...state, status: action.payload };

    case FLAME_ACTIONS.SET_USE_MOCK:
      return { ...state, useMock: Boolean(action.payload) };

    case FLAME_ACTIONS.AGGREGATES_PATCH: {
      const { entries = [], mode = "merge", pid, seq, timestamp } = action.payload ?? {};
      const nextAggregates = mergeAggregateList(state.aggregates, entries, mode);
      const nextSeq = seq ?? state.lastSeq + 1;
      const nextTimestamp = timestamp ?? Date.now();

      return {
        ...state,
        pid: pid ?? state.pid,
        previousAggregates: state.aggregates,
        aggregates: nextAggregates,
        history: [
          ...state.history,
          { seq: nextSeq, timestamp: nextTimestamp, aggregates: nextAggregates },
        ].slice(-MAX_HISTORY),
        lastSeq: nextSeq,
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.FRAME_RECEIVED: {
      const frame = action.payload ?? {};
      const nextAggregates = Array.isArray(frame.aggregates)
        ? frame.aggregates
        : state.aggregates;
      const nextSeq = frame.seq ?? state.lastSeq + 1;
      const nextTimestamp = frame.timestamp ?? Date.now();

      return {
        ...state,
        pid: frame.pid ?? state.pid,
        previousAggregates: state.aggregates,
        aggregates: nextAggregates,
        alerts: Array.isArray(frame.alerts) ? frame.alerts : state.alerts,
        history: [...state.history, frame].slice(-MAX_HISTORY),
        lastSeq: nextSeq,
        lastUpdatedAt: nextTimestamp,
      };
    }

    case FLAME_ACTIONS.ALERT_RECEIVED: {
      const alert = action.payload;
      if (!alert) return state;
      return {
        ...state,
        alerts: [alert, ...state.alerts].slice(0, MAX_ALERTS),
      };
    }

    case FLAME_ACTIONS.CLEAR_ALERTS:
      return { ...state, alerts: [] };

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

const FlameStateContext = createContext(null);
const FlameDispatchContext = createContext(null);

export function FlameStoreProvider({ children }) {
  const [state, dispatch] = useReducer(flameReducer, initialFlameState);

  const actions = useMemo(
    () => ({
      hydrateTelemetry: (payload) =>
        dispatch({ type: FLAME_ACTIONS.HYDRATE_TELEMETRY, payload }),
      setStatus: (status) =>
        dispatch({ type: FLAME_ACTIONS.SET_STATUS, payload: status }),
      setUseMock: (useMock) =>
        dispatch({ type: FLAME_ACTIONS.SET_USE_MOCK, payload: useMock }),
      patchAggregates: (payload) =>
        dispatch({ type: FLAME_ACTIONS.AGGREGATES_PATCH, payload }),
      receiveFrame: (frame) =>
        dispatch({ type: FLAME_ACTIONS.FRAME_RECEIVED, payload: frame }),
      receiveAlert: (alert) =>
        dispatch({ type: FLAME_ACTIONS.ALERT_RECEIVED, payload: alert }),
      clearAlerts: () => dispatch({ type: FLAME_ACTIONS.CLEAR_ALERTS }),
      toggleDiffMode: (value) =>
        dispatch({ type: FLAME_ACTIONS.TOGGLE_DIFF_MODE, payload: value }),
      resetStream: () => dispatch({ type: FLAME_ACTIONS.RESET_STREAM }),
    }),
    []
  );

  return (
    <FlameStateContext.Provider value={state}>
      <FlameDispatchContext.Provider value={actions}>
        {children}
      </FlameDispatchContext.Provider>
    </FlameStateContext.Provider>
  );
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