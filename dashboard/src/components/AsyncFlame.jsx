import { forwardRef, useMemo } from "react";
import FlameGraph from "./FlameGraph";
import flameData from "../mocks/flameData.json";

const DEFAULT_ASYNC_PALETTE = ["#2563eb", "#0284c7", "#0d9488", "#4f46e5", "#0891b2"];
const DEFAULT_THREAD_PALETTE = ["#d97706", "#ea580c", "#dc2626", "#ca8a04", "#e11d48"];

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

const AsyncFlame = forwardRef(function AsyncFlame(
  {
    aggregates = flameData.stack_aggregates ?? [],
    mode = "all",
    stackView = "async",
    searchQuery = "",
    activeSearchMatch = null,
    onSearchMatchesChange,
    pid = flameData.metadata?.pid ?? "mock",
    palette,
    selectedAlert = null,
    onClearAlert,
  },
  ref
) {
  const activePalette = useMemo(() => {
    if (Array.isArray(palette) && palette.length > 0) {
      return palette;
    }
    return stackView === "thread" ? DEFAULT_THREAD_PALETTE : DEFAULT_ASYNC_PALETTE;
  }, [palette, stackView]);

  const viewFilteredAggregates = useMemo(() => {
    if (!stackView || stackView === "all") {
      return aggregates ?? [];
    }
    return (aggregates ?? []).filter((entry) => inferStackView(entry) === stackView);
  }, [aggregates, stackView]);

  return (
    <div
      data-stack-view={stackView}
      data-palette={activePalette.join(",")}
      style={{
        overflowAnchor: "none",
        minHeight: 460,
      }}
    >
      <FlameGraph
        ref={ref}
        aggregates={viewFilteredAggregates}
        mode={mode}
        stackView={stackView}
        searchQuery={searchQuery}
        activeSearchMatch={activeSearchMatch}
        onSearchMatchesChange={onSearchMatchesChange}
        pid={pid}
        selectedAlert={selectedAlert}
        onClearAlert={onClearAlert}
      />
    </div>
  );
});

export default AsyncFlame;