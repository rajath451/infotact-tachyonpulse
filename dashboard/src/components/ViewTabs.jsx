export default function ViewTabs({
  activeView = "async", // "async" | "thread"
  onChangeView,
  asyncCount = 0,
  threadCount = 0,
}) {
  const tabs = [
    { id: "async", label: "Async Coroutine Stacks", count: asyncCount },
    { id: "thread", label: "OS Thread Stacks", count: threadCount },
  ];

  return (
    <div
      role="tablist"
      aria-label="Flamegraph stack view"
      style={{
        display: "inline-flex",
        gap: 6,
        padding: 4,
        borderRadius: 8,
        background: "#f1f5f9",
        border: "1px solid #cbd5e1",
        marginBottom: 12,
      }}
    >
      {tabs.map((tab) => {
        const isActive = activeView === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChangeView?.(tab.id)}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "6px 12px",
              borderRadius: 6,
              border: isActive ? "1px solid #0f172a" : "1px solid transparent",
              background: isActive ? "#0f172a" : "transparent",
              color: isActive ? "#ffffff" : "#334155",
              fontSize: 13,
              fontWeight: isActive ? 600 : 500,
              cursor: "pointer",
            }}
          >
            <span>{tab.label}</span>
            <span
              style={{
                fontSize: 11,
                padding: "1px 6px",
                borderRadius: 999,
                background: isActive ? "#334155" : "#e2e8f0",
                color: isActive ? "#f8fafc" : "#475569",
              }}
            >
              {tab.count}
            </span>
          </button>
        );
      })}
    </div>
  );
}