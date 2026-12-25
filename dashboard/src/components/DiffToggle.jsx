import { useMemo, useState } from "react";
import { useFlameState } from "../state/flameStoreContext.js";

function frameKey(item) {
  const view = item?.view_type ?? "async";
  const mode = item?.mode ?? "all";
  const stack = String(item?.stack ?? "");
  return `${view}|${mode}|${stack}`;
}

function frameWeight(item) {
  const raw = item?.sample_count ?? item?.value ?? item?.percentage ?? 0;
  const num = Number(raw);
  return Number.isFinite(num) ? num : 0;
}

function shortFrameLabel(stack) {
  const parts = String(stack ?? "").split(";").filter(Boolean);
  return parts.length > 0 ? parts[parts.length - 1] : "(empty stack)";
}

export default function DiffToggle({
  diffEnabled,
  onToggleDiff,
  aggregates: externalAggregates,
  onSelectFrame,
}) {
  const { aggregates: storeAggregates } = useFlameState();

  const currentAggregates = useMemo(
   () => externalAggregates ?? storeAggregates ?? [],
   [externalAggregates, storeAggregates]
  );

  const [baseline, setBaseline] = useState(null); // { capturedAt, items: Map }
  const [showAllRows, setShowAllRows] = useState(false);

  const handleCaptureBaseline = () => {
    const map = new Map();
    for (const item of currentAggregates) {
      const key = frameKey(item);
      const prev = map.get(key);
      map.set(key, {
        key,
        stack: item?.stack ?? "",
        mode: item?.mode ?? "all",
        view_type: item?.view_type ?? "async",
        weight: (prev?.weight ?? 0) + frameWeight(item),
      });
    }
    setBaseline({
      capturedAt: new Date().toLocaleTimeString(),
      map,
    });
    if (!diffEnabled) {
      onToggleDiff?.(true);
    }
  };

  const handleClearBaseline = () => {
    setBaseline(null);
    onToggleDiff?.(false);
  };

  const diffRows = useMemo(() => {
    if (!baseline?.map) return [];

    const currentMap = new Map();
    for (const item of currentAggregates) {
      const key = frameKey(item);
      const existing = currentMap.get(key);
      currentMap.set(key, {
        key,
        stack: item?.stack ?? "",
        mode: item?.mode ?? "all",
        view_type: item?.view_type ?? "async",
        weight: (existing?.weight ?? 0) + frameWeight(item),
      });
    }

    const allKeys = new Set([...baseline.map.keys(), ...currentMap.keys()]);
    const rows = [];

    for (const key of allKeys) {
      const base = baseline.map.get(key);
      const curr = currentMap.get(key);
      const baseWeight = base?.weight ?? 0;
      const currWeight = curr?.weight ?? 0;
      const delta = currWeight - baseWeight;

      let pctChange = 0;
      let status = "unchanged";

      if (baseWeight === 0 && currWeight > 0) {
        pctChange = 100;
        status = "regression";
      } else if (baseWeight > 0 && currWeight === 0) {
        pctChange = -100;
        status = "improvement";
      } else if (baseWeight > 0) {
        pctChange = ((currWeight - baseWeight) / baseWeight) * 100;
        if (pctChange >= 5) status = "regression";
        else if (pctChange <= -5) status = "improvement";
      }

      rows.push({
        key,
        stack: (curr ?? base)?.stack ?? "",
        mode: (curr ?? base)?.mode ?? "all",
        view_type: (curr ?? base)?.view_type ?? "async",
        baseWeight,
        currWeight,
        delta,
        pctChange,
        status,
      });
    }

    rows.sort((a, b) => Math.abs(b.pctChange) - Math.abs(a.pctChange));
    return rows;
  }, [baseline, currentAggregates]);

  const summary = useMemo(() => {
    let regressions = 0;
    let improvements = 0;
    for (const r of diffRows) {
      if (r.status === "regression") regressions += 1;
      else if (r.status === "improvement") improvements += 1;
    }
    return { regressions, improvements };
  }, [diffRows]);

  const visibleRows = showAllRows ? diffRows : diffRows.slice(0, 8);

  return (
    <section
      className="diff-toggle-panel"
      aria-label="Differential Flamegraph Toggle"
      style={{
        border: "1px solid #e5e7eb",
        borderRadius: 8,
        padding: 12,
        marginBottom: 16,
        background: "#ffffff",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 10,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <strong>Diff View</strong>
          <button
            type="button"
            aria-pressed={Boolean(diffEnabled)}
            disabled={!baseline}
            onClick={() => onToggleDiff?.(!diffEnabled)}
            style={{
              padding: "4px 10px",
              borderRadius: 6,
              border: "1px solid #d1d5db",
              background: diffEnabled ? "#111827" : "#f9fafb",
              color: diffEnabled ? "#ffffff" : "#111827",
              cursor: baseline ? "pointer" : "not-allowed",
            }}
          >
            {diffEnabled ? "Diff Mode: ON" : "Diff Mode: OFF"}
          </button>

          <button
            type="button"
            onClick={handleCaptureBaseline}
            style={{
              padding: "4px 10px",
              borderRadius: 6,
              border: "1px solid #d1d5db",
              background: "#f3f4f6",
              cursor: "pointer",
            }}
          >
            {baseline ? "Re-capture Baseline" : "Capture Baseline"}
          </button>

          {baseline ? (
            <button
              type="button"
              onClick={handleClearBaseline}
              style={{
                padding: "4px 10px",
                borderRadius: 6,
                border: "1px solid #e5e7eb",
                background: "#ffffff",
                cursor: "pointer",
              }}
            >
              Clear Baseline
            </button>
          ) : null}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 12 }}>
          {baseline ? (
            <>
              <span style={{ color: "#6b7280" }}>Baseline: {baseline.capturedAt}</span>
              <span style={{ color: "#991b1b", fontWeight: 600 }}>
                +{summary.regressions} regressions
              </span>
              <span style={{ color: "#166534", fontWeight: 600 }}>
                -{summary.improvements} improvements
              </span>
            </>
          ) : (
            <span style={{ color: "#6b7280" }}>
              Capture a Commit A / current snapshot to compare +% vs -% frames
            </span>
          )}
        </div>
      </div>

      {diffEnabled && baseline ? (
        <div style={{ marginTop: 10 }}>
          {visibleRows.length === 0 ? (
            <p style={{ fontSize: 13, color: "#6b7280", margin: 0 }}>
              No stack frames available to diff.
            </p>
          ) : (
            <ul
              style={{
                listStyle: "none",
                padding: 0,
                margin: 0,
                display: "grid",
                gap: 6,
              }}
            >
              {visibleRows.map((row) => {
                const isReg = row.status === "regression";
                const isImp = row.status === "improvement";
                const bg = isReg ? "#fef2f2" : isImp ? "#f0fdf4" : "#f9fafb";
                const border = isReg ? "#fecaca" : isImp ? "#bbf7d0" : "#e5e7eb";
                const accent = isReg ? "#991b1b" : isImp ? "#166534" : "#374151";
                const sign = row.pctChange > 0 ? "+" : "";

                return (
                  <li
                    key={row.key}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                      padding: "6px 10px",
                      borderRadius: 6,
                      border: `1px solid ${border}`,
                      background: bg,
                      fontSize: 12,
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectFrame?.(row)}
                      title={row.stack}
                      style={{
                        background: "transparent",
                        border: "none",
                        padding: 0,
                        textAlign: "left",
                        cursor: onSelectFrame ? "pointer" : "default",
                        color: "#111827",
                        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      {shortFrameLabel(row.stack)}
                    </button>

                    <div style={{ display: "flex", alignItems: "center", gap: 8, shrink: 0 }}>
                      <span style={{ color: "#4b5563" }}>
                        {row.baseWeight} → {row.currWeight}
                      </span>
                      <span style={{ color: accent, fontWeight: 700, minWidth: 64, textAlign: "right" }}>
                        {sign}
                        {row.pctChange.toFixed(1)}%
                      </span>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {diffRows.length > 8 ? (
            <button
              type="button"
              onClick={() => setShowAllRows((prev) => !prev)}
              style={{
                marginTop: 8,
                fontSize: 12,
                background: "transparent",
                border: "none",
                color: "#2563eb",
                cursor: "pointer",
                padding: 0,
              }}
            >
              {showAllRows ? "Show top 8" : `Show all (${diffRows.length})`}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}