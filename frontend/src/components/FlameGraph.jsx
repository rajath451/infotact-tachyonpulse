import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import * as d3 from "d3";
import flamegraph from "d3-flame-graph";
import flameData from "../mocks/flameData.json";
import { buildFlameTree } from "../utils/flameTree";

const FlameGraph = forwardRef(function FlameGraph(
  {
    aggregates = flameData.stack_aggregates ?? [],
    mode = "all",
    searchQuery = "",
    pid = flameData.metadata?.pid ?? "mock",
  },
  ref
) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const [selectedFrame, setSelectedFrame] = useState(null);
  const [containerWidth, setContainerWidth] = useState(800);

  useImperativeHandle(ref, () => ({
    resetZoom: () => {
      if (chartRef.current) {
        chartRef.current.resetZoom();
      }
      setSelectedFrame(null);
    },
  }));

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const updateWidth = () => {
      const measured = el.clientWidth;
      if (measured > 0) {
        setContainerWidth(Math.max(measured, 320));
      }
    };

    updateWidth();

    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => {
        updateWidth();
      });
      observer.observe(el);
      return () => observer.disconnect();
    }

    window.addEventListener("resize", updateWidth);
    return () => window.removeEventListener("resize", updateWidth);
  }, []);

  const filteredAggregates = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();

    return aggregates.filter((entry) => {
      const matchesMode = !mode || mode === "all" || entry.mode === mode;
      const matchesSearch = !query || (entry.stack && entry.stack.toLowerCase().includes(query));
      return matchesMode && matchesSearch;
    });
  }, [aggregates, mode, searchQuery]);

  const tree = useMemo(
    () => buildFlameTree(filteredAggregates, `pid:${pid ?? "mock"}`),
    [filteredAggregates, pid]
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || tree.value === 0) return;

    d3.select(el).selectAll("*").remove();

    const chart = flamegraph()
      .width(containerWidth)
      .cellHeight(22)
      .transitionDuration(250)
      .selfValue(false)
      .onClick((node) => {
        setSelectedFrame({
          name: node.data.name,
          value: node.data.value,
        });
      });

    chartRef.current = chart;
    d3.select(el).datum(tree).call(chart);

    return () => {
      d3.select(el).selectAll("*").remove();
    };
  }, [tree, containerWidth]);

  return (
    <section
      style={{
        border: "1px solid #e2e8f0",
        borderRadius: 8,
        padding: 16,
        background: "#ffffff",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 10 }}>
        <h2 style={{ margin: 0, fontSize: 16 }}>
          FlameGraph ({mode}){searchQuery.trim() ? ` · "${searchQuery.trim()}"` : ""}
        </h2>
        <span style={{ fontSize: 13, color: "#475569" }}>Total Samples: {tree.value}</span>
      </div>

      {selectedFrame && (
        <p style={{ margin: "0 0 12px", fontSize: 13, color: "#0f172a" }}>
          Inspected: <strong>{selectedFrame.name}</strong> — {selectedFrame.value} samples
        </p>
      )}

      {tree.value === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>
          No stack aggregate samples match the current mode or search filter.
        </p>
      ) : (
        <div ref={containerRef} style={{ width: "100%", overflowX: "auto" }} />
      )}
    </section>
  );
});

export default FlameGraph;