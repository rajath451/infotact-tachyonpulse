import { useEffect, useMemo, useRef, useState } from "react";
import flameData from "../mocks/flameData.json";
import week2Capture from "../mocks/week2_capture.json";
import { validateAndNormalizeTelemetry } from "../utils/telemetrySchema";

const DEFAULT_WS_URL = import.meta.env.VITE_WS_URL || "ws://127.0.0.1:8000/ws/stream";

function buildNormalizedSnapshot(captureData, fallbackData) {
  const captureResult = validateAndNormalizeTelemetry(captureData, "week2_capture.json");
  const fallbackResult = validateAndNormalizeTelemetry(fallbackData, "flameData.json");

  if (import.meta.env.DEV) {
    if (captureResult.issues.length > 0) {
      console.warn("[useTelemetry] week2_capture.json schema issues:", captureResult.issues);
    }
    if (fallbackResult.issues.length > 0) {
      console.warn("[useTelemetry] flameData.json schema issues:", fallbackResult.issues);
    }
  }

  const hasCaptureAggregates = captureResult.aggregates.length > 0;
  const hasCaptureAlerts = captureResult.alerts.length > 0;

  return {
    pid: captureResult.pid ?? fallbackResult.pid ?? null,
    aggregates: hasCaptureAggregates ? captureResult.aggregates : fallbackResult.aggregates,
    alerts: hasCaptureAlerts ? captureResult.alerts : fallbackResult.alerts,
    schemaIssues: [...captureResult.issues, ...fallbackResult.issues],
  };
}

export function useTelemetry(wsUrl = DEFAULT_WS_URL) {
  const snapshot = useMemo(
    () => buildNormalizedSnapshot(week2Capture, flameData),
    []
  );

  const [useMock, setUseMock] = useState(true);
  const [liveStatus, setLiveStatus] = useState("connecting");
  const [livePid, setLivePid] = useState(snapshot.pid);
  const [liveAggregates, setLiveAggregates] = useState([]);
  const [liveAlerts, setLiveAlerts] = useState([]);
  const wsRef = useRef(null);

  useEffect(() => {
    if (useMock) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      return;
    }

    const socket = new WebSocket(wsUrl);
    wsRef.current = socket;

    socket.onopen = () => {
      setLiveStatus("connected");
      setLivePid(snapshot.pid);
      setLiveAggregates([]);
      setLiveAlerts([]);
    };

    socket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        const eventType = msg.event ?? msg.type;
        const body = msg.data ?? msg.payload;

        if (!body) return;

        if (eventType === "stack_update") {
          const rawAggregates = Array.isArray(body)
            ? body
            : Array.isArray(body.stack_aggregates)
              ? body.stack_aggregates
              : [body];
          setLiveAggregates((prev) => [...prev, ...rawAggregates].slice(-200));

          if (!Array.isArray(body) && body.pid !== undefined) {
            setLivePid(body.pid);
          }
        } else if (eventType === "blocker_alert") {
          setLiveAlerts((prev) => [body, ...prev].slice(0, 50));
        } else if (eventType === "status" && body.pid !== undefined) {
          setLivePid(body.pid);
        }
      } catch {
        // Ignore malformed WebSocket frames
      }
    };

    socket.onerror = () => {
      setLiveStatus("disconnected");
    };

    socket.onclose = () => {
      setLiveStatus("disconnected");
    };

    return () => {
      socket.close();
      wsRef.current = null;
    };
  }, [useMock, wsUrl, snapshot.pid]);

  const handleToggleMock = (nextUseMock) => {
    if (!nextUseMock) {
      setLiveStatus("connecting");
    }
    setUseMock(nextUseMock);
  };

  return {
    pid: useMock ? snapshot.pid : livePid,
    aggregates: useMock ? snapshot.aggregates : liveAggregates,
    alerts: useMock ? snapshot.alerts : liveAlerts,
    status: useMock ? "mock" : liveStatus,
    useMock,
    setUseMock: handleToggleMock,
    schemaIssues: snapshot.schemaIssues,
  };
}