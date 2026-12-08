import { useEffect, useRef, useState } from "react";
import flameData from "../mocks/flameData.json";

const DEFAULT_WS_URL = import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/telemetry";
const MOCK_PID = flameData.metadata?.pid ?? null;
const MOCK_AGGREGATES = flameData.stack_aggregates ?? [];
const MOCK_ALERTS = flameData.blocker_alerts ?? [];

export function useTelemetry(wsUrl = DEFAULT_WS_URL) {
  const [useMock, setUseMock] = useState(true);
  const [liveStatus, setLiveStatus] = useState("connecting");
  const [livePid, setLivePid] = useState(MOCK_PID);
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
      setLivePid(MOCK_PID);
      setLiveAggregates([]);
      setLiveAlerts([]);
    };

    socket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.event === "stack_update" && msg.payload) {
          const incoming = Array.isArray(msg.payload) ? msg.payload : [msg.payload];
          setLiveAggregates((prev) => [...prev, ...incoming].slice(-200));
        } else if (msg.event === "blocker_alert" && msg.payload) {
          setLiveAlerts((prev) => [msg.payload, ...prev].slice(0, 50));
        } else if (msg.event === "status" && msg.payload?.pid) {
          setLivePid(msg.payload.pid);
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
  }, [useMock, wsUrl]);

  const handleToggleMock = (nextUseMock) => {
    if (!nextUseMock) {
      setLiveStatus("connecting");
    }
    setUseMock(nextUseMock);
  };

  return {
    pid: useMock ? MOCK_PID : livePid,
    aggregates: useMock ? MOCK_AGGREGATES : liveAggregates,
    alerts: useMock ? MOCK_ALERTS : liveAlerts,
    status: useMock ? "mock" : liveStatus,
    useMock,
    setUseMock: handleToggleMock,
  };
}