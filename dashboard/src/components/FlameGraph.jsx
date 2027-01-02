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

function collectTreeMatches(node, queryLower, path = [], out = []) {
  if (!node || typeof node !== "object") return out;

  const name = typeof node.name === "string" ? node.name : "";
  const moduleName =
    typeof node.module === "string"
      ? node.module
      : typeof node.file === "string"
        ? node.file
        : "";
  const currentPath = [...path, name || "(anonymous)"];
  const haystack = `${name} ${moduleName}`.toLowerCase();

  if (queryLower && haystack.includes(queryLower)) {
    out.push({
      id: `${currentPath.join(" > ")}#${out.length}`,
      name: name || "(anonymous)",
      module: moduleName,
      path: currentPath,
      value: Number(node.value) || 0,
    });
  }

  const children = Array.isArray(node.children) ? node.children : [];
  for (const child of children) {
    collectTreeMatches(child, queryLower, currentPath, out);
  }

  return out;
}

function applySearchHighlight(containerEl, query, activeMatchName = null) {
  if (!containerEl) return 0;

  const normalizedQuery = String(query ?? "").trim().toLowerCase();
  const activeLower = activeMatchName ? String(activeMatchName).toLowerCase() : null;
  const groups = Array.from(containerEl.querySelectorAll("g.d3-flame-graph-node, svg g"));

  let matchCount = 0;

  for (const g of groups) {
    const rect = g.querySelector("rect");
    if (!rect) continue;

    const label = (
      g.querySelector("title")?.textContent ||
      g.querySelector("text")?.textContent ||
      ""
    ).toLowerCase();

    const isMatch = Boolean(normalizedQuery && label.includes(normalizedQuery));
    const isFocused = Boolean(activeLower && label.includes(activeLower));

    if (isMatch) matchCount += 1;

    if (isFocused) {
      rect.style.stroke = "#f59e0b";
      rect.style.strokeWidth = "2.5px";
      rect.style.opacity = "1";
    } else if (isMatch) {
      rect.style.stroke = "#0ea5e9";
      rect.style.strokeWidth = "1.5px";
      rect.style.opacity = "1";
    } else if (normalizedQuery) {
      rect.style.opacity = "0.45";
    } else {
      rect.style.stroke = "";
      rect.style.strokeWidth = "";
      rect.style.opacity = "";
    }
  }

  return matchCount;
}

const FlameGraph = forwardRef(function FlameGraph(
  {
    aggregates = flameData.stack_aggregates ?? [],
    mode = "all",
    stackView = "async",
    searchQuery = "",
    activeSearchMatch = null,
    onSearchMatchesChange,
    pid = flameData.metadata?.pid ?? "mock",
    selectedAlert = null,
    onClearAlert,
  },
  ref
) {
  const sectionRef = useRef(null);
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const zoomPathRef = useRef([]); // Retain zoomed frame path across live 2s redraws
  const [selectedFrame, setSelectedFrame] = useState(null);
  const [hoveredFrame, setHoveredFrame] = useState(null);
  const [containerWidth, setContainerWidth] = useState(800);
  const [matchedNodeCount, setMatchedNodeCount] = useState(0);

  const filteredAggregates = useMemo(() => {
    return aggregates.filter((entry) => {
      const matchesView = !stackView || stackView === "all" || inferStackView(entry) === stackView;
      const matchesMode = !mode || mode === "all" || entry.mode === mode;
      return matchesView && matchesMode;
    });
  }, [aggregates, stackView, mode]);

  const tree = useMemo(
    () => buildFlameTree(filteredAggregates, `pid:${pid ?? "mock"}:${stackView}`),
    [filteredAggregates, pid, stackView]
  );

  useEffect(() => {
    if (typeof onSearchMatchesChange !== "function") return;
    const q = searchQuery.trim().toLowerCase();
    const matches = q ? collectTreeMatches(tree, q) : [];
    onSearchMatchesChange(matches);
  }, [tree, searchQuery, onSearchMatchesChange]);

  useImperativeHandle(ref, () => ({
    containerEl: containerRef.current,
    resetZoom: () => {
      if (chartRef.current && typeof chartRef.current.resetZoom === "function") {
        chartRef.current.resetZoom();
      }
      zoomPathRef.current = [];
      setSelectedFrame(null);
      if (containerRef.current) {
        highlightFlamegraphFrame(containerRef.current, null);
        applySearchHighlight(containerRef.current, "", null);
      }
      setMatchedNodeCount(0);
    },
    zoomToMatch: (match) => {
      if (!match || !containerRef.current) return;
      applySearchHighlight(containerRef.current, searchQuery, match.name);

      const targetLower = String(match.name).toLowerCase();
      const groups = Array.from(containerRef.current.querySelectorAll("g"));
      const targetGroup = groups.find((g) => {
        const text = (
          g.querySelector("title")?.textContent ||
          g.querySelector("text")?.textContent ||
          ""
        ).toLowerCase();
        return text.includes(targetLower);
      });

      if (targetGroup && typeof targetGroup.scrollIntoView === "function") {
        targetGroup.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
      }
    },
  }));

  useEffect(() => {
    const el = sectionRef.current;
    if (!el) return;

    let rafId = null;
    const updateWidth = () => {
      const measured = el.clientWidth - 32; // account for section horizontal padding (16px * 2)
      if (measured > 0) {
        const nextWidth = Math.max(measured, 320);
        setContainerWidth((prev) => (Math.abs(prev - nextWidth) < 2 ? prev : nextWidth));
      }
    };

    const scheduleWidth = () => {
      if (rafId != null) cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(updateWidth);
    };

    updateWidth();

    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(scheduleWidth);
      observer.observe(el);
      return () => {
        observer.disconnect();
        if (rafId != null) cancelAnimationFrame(rafId);
      };
    }

    window.addEventListener("resize", scheduleWidth);
    return () => {
      window.removeEventListener("resize", scheduleWidth);
      if (rafId != null) cancelAnimationFrame(rafId);
    };
  }, []);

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
      .inverted(true)
      .transitionDuration(180)
      .selfValue(false)
      .onClick((node) => {
        if (typeof node?.ancestors === "function") {
          zoomPathRef.current = node
            .ancestors()
            .reverse()
            .map((item) => item?.data?.name)
            .filter((name) => typeof name === "string");
        }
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
    if (zoomPathRef.current.length > 0 && !applyZoomPath(tree, zoomPathRef.current)) {
      zoomPathRef.current = [];
    }
    d3.select(el).datum(tree).call(chart);

    return () => {
      d3.select(el).selectAll("*").remove();
    };
  }, [tree, containerWidth, stackView]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || tree.value === 0) {
      setMatchedNodeCount(0);
      return;
    }

    const count = highlightFlamegraphFrame(el, selectedAlert);
    setMatchedNodeCount(count);
    applySearchHighlight(el, searchQuery, activeSearchMatch?.name ?? null);
  }, [tree, containerWidth, stackView, selectedAlert, searchQuery, activeSearchMatch]);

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
        overflowAnchor: "none",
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
              (
              {matchedNodeCount > 0
                ? `${matchedNodeCount} matching frame(s) highlighted`
                : "no matching frame in current view"}
              )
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

      {/* Fixed-height hover readout prevents layout shift across Async & OS Thread views */}
      <div
        aria-live="polite"
        style={{
          height: 32,
          marginBottom: 10,
          padding: "0 10px",
          borderRadius: 6,
          background: "#f8fafc",
          border: "1px solid #cbd5e1",
          fontSize: 12,
          color: hoveredFrame ? "#0f172a" : "#64748b",
          display: "flex",
          alignItems: "center",
          whiteSpace: "nowrap",
          overflow: "hidden",
          textOverflow: "ellipsis",
        }}
      >
        {hoveredFrame ? (
          <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
            <strong>{hoveredFrame.name}</strong> — {hoveredFrame.value} samples ({hoveredFrame.percent}%)
          </span>
        ) : (
          "Hover a flame frame to inspect sample count and share"
        )}
      </div>

      {/* Fixed-height inspected readout so clicking a frame does not shift the SVG */}
      <div
        style={{
          minHeight: 24,
          marginBottom: 10,
          fontSize: 13,
          color: selectedFrame ? "#0f172a" : "transparent",
          whiteSpace: "nowrap",
          overflow: "hidden",
          textOverflow: "ellipsis",
        }}
        aria-hidden={!selectedFrame}
      >
        {selectedFrame ? (
          <>
            Inspected: <strong>{selectedFrame.name}</strong> — {selectedFrame.value} samples
            {selectedFrame.percent ? ` (${selectedFrame.percent}%)` : ""}
          </>
        ) : (
          "Inspected placeholder"
        )}
      </div>

      {tree.value === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: "#64748b" }}>
          No {viewLabel.toLowerCase()} stack aggregate samples match the current mode filter.
        </p>
      ) : (
        <div
          ref={containerRef}
          className="tp-slim-scroll"
          data-flamegraph-container="true"
          onMouseLeave={() => setHoveredFrame(null)}
          style={{
            width: "100%",
            height: 420,
            overflowX: "auto",
            overflowY: "auto",
            overflowAnchor: "none",
          }}
        />
      )}
    </section>
  );
});

export default FlameGraph;