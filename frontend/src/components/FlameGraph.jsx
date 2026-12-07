import { useEffect, useMemo, useRef, useState } from "react";
import * as d3 from "d3";
import flamegraph from "d3-flame-graph";
import flameData from "../mocks/flameData.json";
import { buildFlameTree } from "../utils/flameTree";

export default function FlameGraph({ mode = "all" }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const [selectedFrame, setSelectedFrame] = useState(null);

  const filteredAggregates = useMemo(() => {
    const list = flameData.stack_aggregates ?? [];
    if (!mode || mode === "all") return list;
    return list.filter((entry) => entry.mode === mode);
  }, [mode]);

  const tree = useMemo(
    () => buildFlameTree(filteredAggregates, `pid:${flameData.metadata?.pid ?? "mock"}`),
    [filteredAggregates]
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || tree.value === 0) return;

    d3.select(el).selectAll("*").remove();

    const width = Math.max(el.clientWidth || 800, 320);
    const chart = flamegraph()
      .width(width)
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
  }, [tree]);

  const handleResetZoom = () => {
    if (chartRef.current) {
      chartRef.current.resetZoom();
      setSelectedFrame(null);
    }
  };

  return (
    <section>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
        <h2>FlameGraph ({mode})</h2>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span>Total Samples: {tree.value}</span>
          <button type="button" onClick={handleResetZoom}>
            Reset Zoom
          </button>
        </div>
      </div>

      {selectedFrame && (
        <p>
          Inspected: <strong>{selectedFrame.name}</strong> — {selectedFrame.value} samples
        </p>
      )}

      {tree.value === 0 ? (
        <p>No stack aggregate samples match mode "{mode}".</p>
      ) : (
        <div ref={containerRef} />
      )}
    </section>
  );
}
