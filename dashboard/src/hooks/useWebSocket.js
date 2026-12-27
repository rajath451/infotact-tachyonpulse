import { useCallback, useEffect, useRef, useState } from "react";
import { useFlameActions } from "../state/flameStoreContext.js";

const DEFAULT_WS_URL =
  import.meta.env?.VITE_WS_PROFILE_URL || "ws://127.0.0.1:8000/ws/profile";

function computeBackoffMs(attempt, baseDelayMs = 1000, maxDelayMs = 15000) {
  const exp = Math.min(maxDelayMs, baseDelayMs * 2 ** Math.max(0, attempt - 1));
  const jitter = Math.floor(Math.random() * 400);
  return exp + jitter;
}

function normalizeMessage(rawData) {
  if (typeof rawData !== "string") return null;
  try {
    return JSON.parse(rawData);
  } catch {
    return null;
  }
}

function inferViewType(stack) {
  const stackStr = String(stack ?? "");
  if (/\bThread-|MainThread|threading\.Thread|ThreadPoolExecutor\b/i.test(stackStr)) {
    return "thread";
  }
  return "async";
}

function normalizeStackAggregate(payload, fallbackTimestamp) {
  const sampleCount = Number(payload?.sample_count ?? payload?.count ?? 0);
  const percentage = Number(payload?.percentage ?? 0);
  const value = Number(payload?.value ?? (sampleCount > 0 ? sampleCount : percentage));

  return {
    pid: payload?.pid,
    mode: payload?.mode ?? "all",
    stack: payload?.stack ?? "",
    sample_count: Number.isFinite(sampleCount) ? sampleCount : 0,
    percentage: Number.isFinite(percentage) ? percentage : 0,
    value: Number.isFinite(value) ? value : 0,
    timestamp: payload?.timestamp ?? fallbackTimestamp ?? Date.now(),
    view_type: payload?.view_type ?? inferViewType(payload?.stack),
  };
}

export function useWebSocket({
  url = DEFAULT_WS_URL,
  enabled = true,
  baseDelayMs = 1000,
  maxDelayMs = 15000,
  maxRetries = Infinity,
  onMessage,
  onHangDump,
} = {}) {
  const { setStatus, receiveFrame, patchAggregates, receiveAlert } = useFlameActions();

  const [connectionState, setConnectionState] = useState(
    enabled ? "connecting" : "idle"
  );
  const [retryCount, setRetryCount] = useState(0);
  const [lastError, setLastError] = useState(null);
  const [lastMessageAt, setLastMessageAt] = useState(null);

  const socketRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const connectRef = useRef(null);
  const retriesRef = useRef(0);
  const manualCloseRef = useRef(false);
  const mountedRef = useRef(true);
  const onMessageRef = useRef(onMessage);
  const onHangDumpRef = useRef(onHangDump);

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    onHangDumpRef.current = onHangDump;
  }, [onHangDump]);

  const clearReconnectTimer = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
  }, []);

  const updateStatus = useCallback(
    (nextState) => {
      if (!mountedRef.current) return;
      setConnectionState(nextState);
      setStatus(nextState);
    },
    [setStatus]
  );

  const dispatchPayload = useCallback(
    (msg) => {
      if (!msg || typeof msg !== "object") return;

      const eventName = msg.event ?? msg.type;
      const envelopeData =
        msg.data && typeof msg.data === "object" ? msg.data : null;

      if (eventName === "ping" || eventName === "pong") return;

      // Backend envelope: { event: "hang_dump", timestamp, data: { type: "hang_dump" | "hang_snapshot", ... } }
      if (
        eventName === "hang_dump" ||
        envelopeData?.type === "hang_dump" ||
        envelopeData?.type === "hang_snapshot"
      ) {
        const dumpPayload = envelopeData ?? msg.payload ?? msg;
        onHangDumpRef.current?.(dumpPayload, msg);
        return;
      }

      // Backend envelope: { event: "status", timestamp, data: { ... } }
      if (eventName === "status") {
        if (Array.isArray(envelopeData?.aggregates)) {
          receiveFrame({
            pid: envelopeData.pid ?? msg.pid,
            seq: envelopeData.seq ?? msg.seq,
            timestamp: envelopeData.timestamp ?? msg.timestamp ?? Date.now(),
            aggregates: envelopeData.aggregates.map((item) =>
              normalizeStackAggregate(item, msg.timestamp)
            ),
            alerts: Array.isArray(envelopeData.alerts)
              ? envelopeData.alerts
              : undefined,
          });
        }
        return;
      }

      // Backend envelope: { event: "stack_update", data: { type: "stack_aggregate", ... } }
      if (
        eventName === "stack_update" ||
        envelopeData?.type === "stack_aggregate"
      ) {
        const payload = envelopeData ?? msg;
        const normalized = normalizeStackAggregate(payload, msg.timestamp);
        patchAggregates({
          entries: [normalized],
          mode: "merge",
          pid: normalized.pid,
          seq: payload.seq ?? msg.seq,
          timestamp: normalized.timestamp,
        });
        return;
      }

      // Backend envelope: { event: "blocker_alert" | "alert", data: { ... } }
      if (
        eventName === "blocker_alert" ||
        eventName === "alert" ||
        msg.alert
      ) {
        receiveAlert(msg.alert ?? envelopeData ?? msg.payload ?? msg);
        if (!envelopeData?.aggregates && !Array.isArray(msg.aggregates)) {
          return;
        }
      }

      if (msg.type === "patch" || msg.type === "aggregates_patch") {
        const rawEntries = msg.entries ?? msg.aggregates ?? [];
        patchAggregates({
          entries: rawEntries.map((item) =>
            normalizeStackAggregate(item, msg.timestamp)
          ),
          mode: msg.mode ?? "merge",
          pid: msg.pid,
          seq: msg.seq,
          timestamp: msg.timestamp,
        });
        return;
      }

      if (
        msg.type === "frame" ||
        msg.type === "profile" ||
        Array.isArray(msg.aggregates)
      ) {
        receiveFrame({
          pid: msg.pid,
          seq: msg.seq,
          timestamp: msg.timestamp ?? Date.now(),
          aggregates: (msg.aggregates ?? []).map((item) =>
            normalizeStackAggregate(item, msg.timestamp)
          ),
          alerts: Array.isArray(msg.alerts) ? msg.alerts : undefined,
        });
      }
    },
    [patchAggregates, receiveAlert, receiveFrame]
  );

  const disconnect = useCallback(() => {
    manualCloseRef.current = true;
    clearReconnectTimer();

    const ws = socketRef.current;
    socketRef.current = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
        ws.close(1000, "Client disconnected");
      }
    }
    updateStatus("disconnected");
  }, [clearReconnectTimer, updateStatus]);

  const connect = useCallback(() => {
    if (!mountedRef.current || !url) return;
    clearReconnectTimer();

    const existing = socketRef.current;
    if (
      existing &&
      (existing.readyState === WebSocket.OPEN ||
        existing.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    manualCloseRef.current = false;
    updateStatus(retriesRef.current > 0 ? "reconnecting" : "connecting");

    let ws;
    try {
      ws = new WebSocket(url);
    } catch (err) {
      setLastError(err?.message || "Failed to construct WebSocket");
      updateStatus("disconnected");
      return;
    }

    socketRef.current = ws;

    ws.onopen = () => {
      if (!mountedRef.current) return;
      retriesRef.current = 0;
      setRetryCount(0);
      setLastError(null);
      updateStatus("connected");
    };

    ws.onmessage = (event) => {
      if (!mountedRef.current) return;
      const parsed = normalizeMessage(event.data);
      if (!parsed) return;
      setLastMessageAt(Date.now());
      dispatchPayload(parsed);
      onMessageRef.current?.(parsed);
    };

    ws.onerror = () => {
      if (!mountedRef.current) return;
      setLastError("WebSocket transport error");
    };

    ws.onclose = (event) => {
      if (!mountedRef.current) return;
      socketRef.current = null;

      if (manualCloseRef.current || event.code === 1000) {
        updateStatus("disconnected");
        return;
      }

      if (retriesRef.current >= maxRetries) {
        updateStatus("disconnected");
        return;
      }

      retriesRef.current += 1;
      setRetryCount(retriesRef.current);
      updateStatus("reconnecting");

      const delay = computeBackoffMs(retriesRef.current, baseDelayMs, maxDelayMs);
      reconnectTimerRef.current = window.setTimeout(() => {
        connectRef.current?.();
      }, delay);
    };
  }, [
    baseDelayMs,
    clearReconnectTimer,
    dispatchPayload,
    maxDelayMs,
    maxRetries,
    updateStatus,
    url,
  ]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  const sendJson = useCallback((payload) => {
    const ws = socketRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    try {
      ws.send(JSON.stringify(payload));
      return true;
    } catch {
      return false;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;

    const timerId = window.setTimeout(() => {
      if (!mountedRef.current) return;
      if (enabled) {
        connectRef.current?.();
      } else {
        manualCloseRef.current = true;
        clearReconnectTimer();
        const ws = socketRef.current;
        socketRef.current = null;
        if (ws) {
          ws.onopen = null;
          ws.onmessage = null;
          ws.onerror = null;
          ws.onclose = null;
          if (
            ws.readyState === WebSocket.OPEN ||
            ws.readyState === WebSocket.CONNECTING
          ) {
            ws.close(1000, "Client disconnected");
          }
        }
        updateStatus("idle");
      }
    }, 0);

    return () => {
      mountedRef.current = false;
      window.clearTimeout(timerId);
      clearReconnectTimer();
      const ws = socketRef.current;
      socketRef.current = null;
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (
          ws.readyState === WebSocket.OPEN ||
          ws.readyState === WebSocket.CONNECTING
        ) {
          ws.close(1000, "Component unmounted");
        }
      }
    };
  }, [clearReconnectTimer, enabled, updateStatus]);

  return {
    connectionState,
    retryCount,
    lastError,
    lastMessageAt,
    connect,
    disconnect,
    sendJson,
  };
}