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

export function useWebSocket({
  url = DEFAULT_WS_URL,
  enabled = true,
  baseDelayMs = 1000,
  maxDelayMs = 15000,
  maxRetries = Infinity,
  onMessage,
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

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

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

      if (msg.type === "ping" || msg.type === "pong") return;

      if (msg.type === "alert" || msg.alert) {
        receiveAlert(msg.alert ?? msg.payload ?? msg);
      }

      if (msg.type === "patch" || msg.type === "aggregates_patch") {
        patchAggregates({
          entries: msg.entries ?? msg.aggregates ?? [],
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
          aggregates: msg.aggregates ?? [],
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