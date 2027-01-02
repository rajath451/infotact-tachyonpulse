import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import * as d3 from "d3";
import flamegraph from "d3-flame-graph";
import flameData from "../mocks/flameData.json";
import { applyZoomPath, buildFlameTree } from "../utils/flameTree";
import { getPrimaryTargetFrame, highlightFlamegraphFrame } from "../utils/frameMatcher";

const VIEW_PALETTES = {
  async: ["#2563eb", "#0284c7", "#0d9488", "#4f46e5", "#0891b2"],
  thread: ["#d97706", "#ea580c", "#dc2626", "#ca8a04", "#e11d48"],
};

function inferStackView(entry) {
  if (entry?.view_type === "async" || entry?.view_type === "thread") {
    return entry.view_type;
  }
  const stackStr = String(entry?.stack ?? "");
  if (/\bThread-|MainThread|threading\.Thread|ThreadPoolExecutor\b/i.test(stackStr)) {
    return "thread";
  }
  return "async";
}

function getNodePaletteColor(node, palette) {
  const name = String(node?.data?.name ?? "");
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) {
    hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  }
  return palette[hash % palette.length];
}

const FlameGraph = forwardRef(function FlameGraph(
  {
    aggregates = flameData.stack_aggregates ?? [],
    mode = "all",
    stackView = "async",
    searchQuery = "",
    pid = flameData.metadata?.pid ?? "mock",
    selectedAlert = null,
    onClearAlert,
  },
  ref
) {
  const sectionRef = useRef(null);
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const zoomPathRef = useRef([]); // live update ke baad bhi zoom yaad rahe
  const [selectedFrame, setSelectedFrame] = useState(null);
  const [hoveredFrame, setHoveredFrame] = useState(null);
  const [containerWidth, setContainerWidth] = useState(800);
  const [matchedNodeCount, setMatchedNodeCount] = useState(0);

  useImperativeHandle(ref, () => ({
    resetZoom: () => {
      if (chartRef.current) {
        chartRef.current.resetZoom();
      }
      zoomPathRef.current = [];
      setSelectedFrame(null);
      if (containerRef.current) {
        highlightFlamegraphFrame(containerRef.current, null);
      }
      setMatchedNodeCount(0);
    },
  }));

  useEffect(() => {
    const el = sectionRef.current;
    if (!el) return;

    const updateWidth = () => {
      const measured = el.clientWidth - 32; // section padding 16px + 16px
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
      const matchesView = !stackView || stackView === "all" || inferStackView(entry) === stackView;
      const matchesMode = !mode || mode === "all" || entry.mode === mode;
      const matchesSearch = !query || (entry.stack && entry.stack.toLowerCase().includes(query));
      return matchesView && matchesMode && matchesSearch;
    });
  }, [aggregates, stackView, mode, searchQuery]);

  const tree = useMemo(
    () => buildFlameTree(filteredAggregates, `pid:${pid ?? "mock"}:${stackView}`),
    [filteredAggregates, pid, stackView]
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || tree.value === 0) return;

    d3.select(el).selectAll("*").remove();

    const activePalette = VIEW_PALETTES[stackView] ?? VIEW_PALETTES.async;

    const getSharePercent = (value) => {
      if (!tree.value || tree.value <= 0) return "0.0";
      return ((value / tree.value) * 100).toFixed(1);
    };

    const chart = flamegraph()
      .width(containerWidth)
      .cellHeight(22)
      .transitionDuration(250)
      .selfValue(false)
      .onClick((node) => {
        zoomPathRef.current = node.ancestors().reverse().map((item) => item.data.name);
        setSelectedFrame({
          name: node.data.name,
          value: node.data.value,
          percent: getSharePercent(node.data.value),
        });
      });

    if (typeof chart.color === "function") {
      chart.color((node) => getNodePaletteColor(node, activePalette));
    }

    if (typeof chart.onHover === "function") {
      chart.onHover((node) => {
        if (!node || !node.data) {
          setHoveredFrame(null);
          return;
        }
        setHoveredFrame({
          name: node.data.name,
          value: node.data.value,
          percent: getSharePercent(node.data.value),
        });
      });
    }

    chartRef.current = chart;
    applyZoomPath(tree, zoomPathRef.current);
    d3.select(el).datum(tree).call(chart);

    const count = highlightFlamegraphFrame(el, selectedAlert);
    setMatchedNodeCount(count);

    return () => {
      d3.select(el).selectAll("*").remove();
    };
  }, [tree, containerWidth, stackView, selectedAlert]);

  const viewLabel = stackView === "thread" ? "OS Thread" : "Async Await-Chain";
  const targetFrameName = selectedAlert ? getPrimaryTargetFrame(selectedAlert) : null;

  return (
    <section
      ref={sectionRef}
      style={{
        border: "1px solid #e2e8f0",
        borderRadius: 8,
        padding: 16,
        background: "#ffffff",
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          marginBottom: 10,
          flexWrap: "wrap",
        }}
      >
        <h2 style={{ margin: 0, fontSize: 16 }}>
          FlameGraph · {viewLabel} ({mode})
          {searchQuery.trim() ? ` · "${searchQuery.trim()}"` : ""}
        </h2>
        <span style={{ fontSize: 13, color: "#475569" }}>Total Samples: {tree.value}</span>
      </div>

      {selectedAlert && (
        <div
          style={{
            marginBottom: 10,
            padding: "8px 12px",
            borderRadius: 6,
            background: "#fef2f2",
            border: "1px solid #fca5a5",
            fontSize: 12,
            color: "#7f1d1d",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 10,
            flexWrap: "wrap",
          }}
        >
          <div>
            <strong>Alert Highlight:</strong>{" "}
            <code>{targetFrameName || "unknown_frame"}</code>{" "}
            <span>
              ({matchedNodeCount > 0 ? `${matchedNodeCount} matching frame(s) highlighted` : "no matching frame in current view"})
            </span>
          </div>
          {typeof onClearAlert === "function" && (
            <button
              type="button"
              onClick={onClearAlert}
              style={{
                padding: "3px 8px",
                borderRadius: 4,
                border: "1px solid #dc2626",
                background: "#ffffff",
                color: "#991b1b",
                fontSize: 11,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Clear Highlight
            </button>
          )}
        </div>
      )}

      {hoveredFrame && (
        <div
          style={{
            marginBottom: 10,
            padding: "6px 10px",
            borderRadius: 6,
            background: "#f8fafc",
            border: "1px solid #cbd5e1",
            fontSize: 12,
            color: "#0f172a",
          }}
        >
          <strong>{hoveredFrame.name}</strong> — {hoveredFrame.value} samples ({hoveredFrame.percent}%)
        </div>
      )}

      {selectedFrame && (
        <p style={{ margin: "0 0 12px", fontSize: 13, color: "#0f172a" }}>
          Inspected: <strong>{selectedFrame.name}</strong> — {selectedFrame.value} samples
          {selectedFrame.percent ? ` (${selectedFrame.percent}%)` : ""}
        </p>
      )}

      {tree.value === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>
          No {viewLabel.toLowerCase()} stack aggregate samples match the current mode or search filter.
        </p>
      ) : (
        <div
          ref={containerRef}
          onMouseLeave={() => setHoveredFrame(null)}
          style={{ width: "100%", overflowX: "auto" }}
        />
      )}
    </section>
  );
});

export default FlameGraph;