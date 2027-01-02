const STATUS_STYLES = {
  connected: { label: "Live WS", bg: "#dcfce7", fg: "#166534", dot: "#16a34a" },
  connecting: { label: "Connecting", bg: "#fef9c3", fg: "#854d0e", dot: "#ca8a04" },
  reconnecting: { label: "Reconnecting", bg: "#ffedd5", fg: "#9a3412", dot: "#ea580c" },
  disconnected: { label: "Offline", bg: "#fee2e2", fg: "#991b1b", dot: "#dc2626" },
  idle: { label: "Mock / Idle", bg: "#f1f5f9", fg: "#334155", dot: "#64748b" },
};

export default function ConnectionBadge({ status = "idle", retryCount = 0 }) {
  const style = STATUS_STYLES[status] ?? STATUS_STYLES.idle;
  const text =
    status === "reconnecting" && retryCount > 0
      ? `${style.label} (#${retryCount})`
      : style.label;

  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "4px 10px",
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 600,
        backgroundColor: style.bg,
        color: style.fg,
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: "50%",
          backgroundColor: style.dot,
        }}
      />
      {text}
    </span>
  );
}