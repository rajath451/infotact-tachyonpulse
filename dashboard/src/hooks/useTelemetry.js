import { useCallback, useEffect, useRef, useState } from "react";
import flameData from "../mocks/flameData.json";

const DEFAULT_POLL_INTERVAL_MS = 3000;
const ENV_POLLING_ENABLED =
  import.meta.env.VITE_ENABLE_TELEMETRY_POLLING === "true";

function normalizeTelemetryPayload(payload) {
  const data = payload?.data ?? payload ?? {};
  const metadata = data.metadata ?? {};

  return {
    pid: data.pid ?? metadata.pid ?? flameData.metadata?.pid ?? null,
    aggregates: Array.isArray(data.stack_aggregates)
      ? data.stack_aggregates
      : Array.isArray(data.aggregates)
        ? data.aggregates
        : [],
    alerts: Array.isArray(data.alerts) ? data.alerts : [],
    status: data.status ?? "ready",
  };
}

export function useTelemetry({
  endpoint = "/api/telemetry",
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  initialUseMock = true,
  enablePolling = ENV_POLLING_ENABLED,
} = {}) {
  const [useMock, setUseMock] = useState(initialUseMock);
  const [state, setState] = useState(() => ({
    pid: flameData.metadata?.pid ?? null,
    aggregates: flameData.stack_aggregates ?? [],
    alerts: flameData.alerts ?? [],
    status: initialUseMock ? "mock" : "idle",
  }));

  const activeControllerRef = useRef(null);
  const timerRef = useRef(null);

  const clearPolling = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (activeControllerRef.current) {
      activeControllerRef.current.abort();
      activeControllerRef.current = null;
    }
  }, []);

  const refresh = useCallback(async () => {
    if (!useMock || !enablePolling || !endpoint) return;

    if (activeControllerRef.current) {
      activeControllerRef.current.abort();
    }

    const controller = new AbortController();
    activeControllerRef.current = controller;

    try {
      const response = await fetch(endpoint, {
        signal: controller.signal,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        throw new Error(`Telemetry HTTP ${response.status}`);
      }
      const json = await response.json();
      if (controller.signal.aborted) return;

      const normalized = normalizeTelemetryPayload(json);
      setState((prev) => ({ ...prev, ...normalized }));
    } catch (err) {
      if (err?.name === "AbortError" || controller.signal.aborted) return;
      setState((prev) => ({ ...prev, status: "error" }));
    } finally {
      if (activeControllerRef.current === controller) {
        activeControllerRef.current = null;
      }
    }
  }, [useMock, enablePolling, endpoint]);

  const updateUseMock = useCallback(
    (nextUseMock) => {
      const normalizedNext = Boolean(nextUseMock);
      if (!normalizedNext) {
        clearPolling();
      }
      setUseMock(normalizedNext);
      setState((prev) => ({
        ...prev,
        ...(normalizedNext
          ? {
              pid: flameData.metadata?.pid ?? prev.pid,
              aggregates: flameData.stack_aggregates ?? prev.aggregates,
              alerts: flameData.alerts ?? prev.alerts,
              status: "mock",
            }
          : {
              status: "paused",
            }),
      }));
    },
    [clearPolling]
  );

  useEffect(() => {
    if (!useMock || !enablePolling || !endpoint) {
      clearPolling();
      return undefined;
    }

    let cancelled = false;
    let currentController = null;

    const runPollCycle = async () => {
      if (cancelled) return;

      if (currentController) {
        currentController.abort();
      }
      const controller = new AbortController();
      currentController = controller;
      activeControllerRef.current = controller;

      try {
        const response = await fetch(endpoint, {
          signal: controller.signal,
          headers: { Accept: "application/json" },
        });
        if (!response.ok) {
          throw new Error(`Telemetry HTTP ${response.status}`);
        }
        const json = await response.json();
        if (cancelled || controller.signal.aborted) return;

        const normalized = normalizeTelemetryPayload(json);
        setState((prev) => ({ ...prev, ...normalized }));
      } catch (err) {
        if (cancelled || err?.name === "AbortError" || controller.signal.aborted) {
          return;
        }
        setState((prev) => ({ ...prev, status: "error" }));
      } finally {
        if (activeControllerRef.current === controller) {
          activeControllerRef.current = null;
        }
      }

      if (cancelled) return;
      timerRef.current = window.setTimeout(() => {
        void runPollCycle();
      }, pollIntervalMs);
    };

    timerRef.current = window.setTimeout(() => {
      void runPollCycle();
    }, 0);

    return () => {
      cancelled = true;
      if (currentController) {
        currentController.abort();
      }
      clearPolling();
    };
  }, [useMock, enablePolling, endpoint, pollIntervalMs, clearPolling]);

  return {
    pid: state.pid,
    aggregates: state.aggregates,
    alerts: state.alerts,
    status: state.status,
    useMock,
    setUseMock: updateUseMock,
    refresh,
  };
}

export default useTelemetry;