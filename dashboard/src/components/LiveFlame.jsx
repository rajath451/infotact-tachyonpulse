import { useEffect, useMemo, useRef, useState } from "react";
import { useFlameState } from "../state/flameStore.jsx";

function buildFlameTree(aggregates = []) {
  const root = { name: "root", value: 0, children: new Map() };

  for (const entry of aggregates) {
    if (!entry) continue;
    const rawStack =
      typeof entry.stack === "string"
        ? entry.stack
        : Array.isArray(entry.stack)
          ? entry.stack.join(";")
          : entry.name || entry.id || "unknown";
    const value = Number(entry.value ?? entry.samples ?? entry.count ?? 0);
    if (!Number.isFinite(value) || value <= 0) continue;

    const frames = rawStack
      .split(";")
      .map((s) => s.trim())
      .filter(Boolean);

    if (frames.length === 0) frames.push("unknown");

    root.value += value;
    let cursor = root;
    for (const frameName of frames) {
      let child = cursor.children.get(frameName);
      if (!child) {
        child = { name: frameName, value: 0, children: new Map() };
        cursor.children.set(frameName, child);
      }
      child.value += value;
      cursor = child;
    }
  }

  function finalize(node) {
    const children = Array.from(node.children.values())
      .map(finalize)
      .sort((a, b) => b.value - a.value);
    return {
      name: node.name,
      value: node.value,
      children,
    };
  }

  return finalize(root);
}

export default function LiveFlame({
  intervalMs = 2000,
  onSelectFrame,
  maxRows = 12,
}) {
  const { aggregates, status, lastSeq, lastPid, lastUpdatedAt } = useFlameState();
  const [throttledAggregates, setThrottledAggregates] = useState(aggregates);
  const lastRenderAtRef = useRef(0);
  const pendingTimerRef = useRef(null);

  useEffect(() => {
    const now = Date.now();
    const elapsed = now - lastRenderAtRef.current;

    const applyUpdate = () => {
      lastRenderAtRef.current = Date.now();
      setThrottledAggregates(aggregates);
    };

    if (lastRenderAtRef.current === 0 || elapsed >= intervalMs) {
      if (pendingTimerRef.current !== null) {
        window.clearTimeout(pendingTimerRef.current);
        pendingTimerRef.current = null;
      }
      const timerId = window.setTimeout(applyUpdate, 0);
      return () => window.clearTimeout(timerId);
    }

    if (pendingTimerRef.current === null) {
      pendingTimerRef.current = window.setTimeout(() => {
        pendingTimerRef.current = null;
        applyUpdate();
      }, intervalMs - elapsed);
    }

    return () => {
      if (pendingTimerRef.current !== null) {
        window.clearTimeout(pendingTimerRef.current);
        pendingTimerRef.current = null;
      }
    };
  }, [aggregates, intervalMs]);

  const tree = useMemo(() => buildFlameTree(throttledAggregates), [throttledAggregates]);
  const topStacks = useMemo(() => {
    const rows = Array.isArray(throttledAggregates) ? [...throttledAggregates] : [];
    rows.sort((a, b) => (Number(b?.value) || 0) - (Number(a?.value) || 0));
    return rows.slice(0, maxRows);
  }, [maxRows, throttledAggregates]);

  const totalValue = tree.value || 1;

  return (
    <section
      style={{
        border: "1px solid #e2e8f0",
        borderRadius: 12,
        padding: 16,
        backgroundColor: "#ffffff",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 8,
          marginBottom: 12,
        }}
      >
        <div>
          <h3 style={{ margin: 0, fontSize: 16 }}>Live Flame Stream</h3>
          <div style={{ fontSize: 12, color: "#64748b" }}>
            Status: <strong>{status}</strong>
            {lastPid ? ` · PID ${lastPid}` : ""}
            {typeof lastSeq === "number" ? ` · Seq #${lastSeq}` : ""}
            {lastUpdatedAt
              ? ` · Updated ${new Date(lastUpdatedAt).toLocaleTimeString()}`
              : ""}
          </div>
        </div>
        <div style={{ fontSize: 12, color: "#475569" }}>
          Cadence: {Math.round(intervalMs / 1000)}s · Stacks: {throttledAggregates.length}
        </div>
      </div>

      {topStacks.length === 0 ? (
        <div
          style={{
            padding: 24,
            textAlign: "center",
            color: "#64748b",
            backgroundColor: "#f8fafc",
            borderRadius: 8,
            fontSize: 13,
          }}
        >
          Waiting for live profile frames from <code>/ws/profile</code>...
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {topStacks.map((item, idx) => {
            const val = Number(item?.value) || 0;
            const pct = Math.max(2, Math.min(100, (val / totalValue) * 100));
            const label =
              typeof item?.stack === "string" ? item.stack : item?.id || `frame-${idx}`;

            return (
              <button
                key={item?.id ?? `${label}-${idx}`}
                type="button"
                onClick={() => onSelectFrame?.(item)}
                style={{
                  position: "relative",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  width: "100%",
                  padding: "8px 12px",
                  border: "1px solid #fed7aa",
                  borderRadius: 6,
                  background: "#fff7ed",
                  cursor: "pointer",
                  overflow: "hidden",
                  textAlign: "left",
                }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    position: "absolute",
                    inset: "0 auto 0 0",
                    width: `${pct}%`,
                    backgroundColor: "rgba(249, 115, 22, 0.22)",
                    transition: "width 300ms ease-out",
                  }}
                />
                <span
                  style={{
                    position: "relative",
                    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                    fontSize: 12,
                    color: "#7c2d12",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                    paddingRight: 12,
                  }}
                >
                  {label}
                </span>
                <span
                  style={{
                    position: "relative",
                    fontSize: 12,
                    fontWeight: 600,
                    color: "#9a3412",
                    flexShrink: 0,
                  }}
                >
                  {val}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}