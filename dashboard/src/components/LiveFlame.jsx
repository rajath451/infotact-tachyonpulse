import { useEffect, useMemo, useRef, useState } from "react";
import { select } from "d3-selection";
import flamegraph from "d3-flame-graph";
import { useFlameState } from "../state/flameStoreContext.js";

const RESIZE_THRESHOLD_PX = 16;
const RESIZE_DEBOUNCE_MS = 120;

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

function destroyChartInstance(chartRef, chartHostRef) {
  const chart = chartRef.current;
  chartRef.current = null;

  if (chart && typeof chart.destroy === "function") {
    try {
      chart.destroy();
    } catch {
      // Ignore teardown errors if the SVG was already detached.
    }
  }

  if (chartHostRef.current) {
    chartHostRef.current.replaceChildren();
  }
}

export default function LiveFlame({
  intervalMs = 2000,
  onSelectFrame,
  height = 280,
  maxRows = 8,
}) {
  const { aggregates, status, lastSeq, lastPid, lastUpdatedAt } = useFlameState();
  const [throttledAggregates, setThrottledAggregates] = useState(aggregates);
  const [chartError, setChartError] = useState(null);
  const [chartWidth, setChartWidth] = useState(800);

  const lastRenderAtRef = useRef(0);
  const pendingTimerRef = useRef(null);
  const errorTimerRef = useRef(null);
  const chartErrorRef = useRef(null);
  const containerRef = useRef(null);
  const chartHostRef = useRef(null);
  const chartRef = useRef(null);
  const committedWidthRef = useRef(0);
  const resizeTimerRef = useRef(null);
  const resizeRafRef = useRef(null);
  const onSelectFrameRef = useRef(onSelectFrame);

  useEffect(() => {
    onSelectFrameRef.current = onSelectFrame;
  }, [onSelectFrame]);

  // Observe container width with quantization + rAF debounce to avoid per-pixel rebuilds.
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;

    const commitWidth = (rawWidth) => {
      const rounded = Math.max(320, Math.round(rawWidth));
      const delta = Math.abs(rounded - committedWidthRef.current);
      if (committedWidthRef.current !== 0 && delta < RESIZE_THRESHOLD_PX) {
        return;
      }
      committedWidthRef.current = rounded;
      setChartWidth(rounded);
    };

    const initialWidth =
      el.clientWidth || el.getBoundingClientRect?.().width || 800;
    commitWidth(initialWidth);

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;

      const measured =
        entry.contentBoxSize?.[0]?.inlineSize ??
        entry.contentRect?.width ??
        el.clientWidth ??
        0;
      if (!measured) return;

      if (resizeTimerRef.current !== null) {
        window.clearTimeout(resizeTimerRef.current);
      }

      resizeTimerRef.current = window.setTimeout(() => {
        resizeTimerRef.current = null;
        if (resizeRafRef.current !== null) {
          window.cancelAnimationFrame(resizeRafRef.current);
        }
        resizeRafRef.current = window.requestAnimationFrame(() => {
          resizeRafRef.current = null;
          commitWidth(measured);
        });
      }, RESIZE_DEBOUNCE_MS);
    });

    observer.observe(el);

    return () => {
      observer.disconnect();
      if (resizeTimerRef.current !== null) {
        window.clearTimeout(resizeTimerRef.current);
        resizeTimerRef.current = null;
      }
      if (resizeRafRef.current !== null) {
        window.cancelAnimationFrame(resizeRafRef.current);
        resizeRafRef.current = null;
      }
    };
  }, []);

  // Throttle incoming WebSocket aggregate updates to the 2s cadence.
  useEffect(() => {
    const now = Date.now();
    const elapsed = now - lastRenderAtRef.current;

    const applyUpdate = () => {
      lastRenderAtRef.current = Date.now();
      chartErrorRef.current = null;
      setChartError(null);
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
  const hasData =
    Array.isArray(throttledAggregates) &&
    throttledAggregates.length > 0 &&
    tree.value > 0;

  const topStacks = useMemo(() => {
    const rows = Array.isArray(throttledAggregates) ? [...throttledAggregates] : [];
    rows.sort((a, b) => (Number(b?.value) || 0) - (Number(a?.value) || 0));
    return rows.slice(0, maxRows);
  }, [maxRows, throttledAggregates]);

  // Create, update, and safely destroy the d3-flame-graph instance.
  useEffect(() => {
    const host = chartHostRef.current;
    if (!host || !hasData) {
      destroyChartInstance(chartRef, chartHostRef);
      return;
    }

    try {
      chartErrorRef.current = null;
      if (!chartRef.current) {
        host.replaceChildren();

        const chart = flamegraph()
          .width(chartWidth)
          .cellHeight(18)
          .minFrameSize(1)
          .transitionDuration(350)
          .onClick((d) => {
            const stackName = d?.data?.name;
            if (!stackName) return;
            onSelectFrameRef.current?.({
              id: stackName,
              stack: stackName,
              value: d?.data?.value ?? 0,
            });
          });

        chartRef.current = chart;
        select(host).datum(tree).call(chart);
      } else {
        chartRef.current.width(chartWidth);
        if (typeof chartRef.current.update === "function") {
          chartRef.current.update(tree);
        } else {
          select(host).datum(tree).call(chartRef.current);
        }
      }
    } catch (err) {
      const message = err?.message || "Failed to render d3-flame-graph";
      chartErrorRef.current = message;
      destroyChartInstance(chartRef, chartHostRef);

      if (errorTimerRef.current !== null) {
        window.clearTimeout(errorTimerRef.current);
      }
      errorTimerRef.current = window.setTimeout(() => {
        errorTimerRef.current = null;
        if (chartErrorRef.current === message) {
          setChartError(message);
        }
      }, 0);
    }
  }, [chartWidth, hasData, height, tree]);

  // Guaranteed cleanup on unmount.
  useEffect(() => {
    return () => {
      if (errorTimerRef.current !== null) {
        window.clearTimeout(errorTimerRef.current);
        errorTimerRef.current = null;
      }
      destroyChartInstance(chartRef, chartHostRef);
    };
  }, []);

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

      {chartError ? (
        <div
          style={{
            padding: 16,
            borderRadius: 8,
            backgroundColor: "#fef2f2",
            color: "#991b1b",
            fontSize: 13,
            marginBottom: 12,
          }}
        >
          Flame graph render error: {chartError}
        </div>
      ) : null}

      <div
        ref={containerRef}
        style={{
          width: "100%",
          minHeight: height,
          overflowX: "auto",
        }}
      >
        {!hasData ? (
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
          <div ref={chartHostRef} style={{ width: "100%" }} />
        )}
      </div>

      {topStacks.length > 0 ? (
        <div
          style={{
            marginTop: 12,
            display: "flex",
            flexWrap: "wrap",
            gap: 6,
            fontSize: 12,
            color: "#475569",
          }}
        >
          {topStacks.map((item, idx) => {
            const label =
              typeof item?.stack === "string" ? item.stack : item?.id || `frame-${idx}`;
            return (
              <button
                key={item?.id ?? `${label}-${idx}`}
                type="button"
                onClick={() => onSelectFrameRef.current?.(item)}
                style={{
                  padding: "4px 8px",
                  borderRadius: 6,
                  border: "1px solid #fed7aa",
                  backgroundColor: "#fff7ed",
                  color: "#7c2d12",
                  cursor: "pointer",
                  fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                }}
              >
                {label.split(";").pop()} ({Number(item?.value) || 0})
              </button>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}