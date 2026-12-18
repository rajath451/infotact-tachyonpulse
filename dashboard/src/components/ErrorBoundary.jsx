import { Component } from "react";

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
      errorInfo: null,
    };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    this.setState({ errorInfo });
    if (import.meta.env.DEV) {
      console.error("[ErrorBoundary]", error, errorInfo);
    }
  }

  handleReset = () => {
    this.setState({ hasError: false, error: null, errorInfo: null });
    if (typeof this.props.onReset === "function") {
      this.props.onReset();
    }
  };

  render() {
    if (this.state.hasError) {
      const sectionLabel = this.props.label || "Dashboard Panel";
      const message =
        this.state.error?.message || "An unexpected rendering error occurred.";

      return (
        <section
          role="alert"
          style={{
            border: "1px solid #ef4444",
            borderRadius: 8,
            padding: 16,
            background: "#fef2f2",
            color: "#7f1d1d",
            marginBottom: 16,
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 12,
              flexWrap: "wrap",
              marginBottom: 8,
            }}
          >
            <h2 style={{ margin: 0, fontSize: 15 }}>
              {sectionLabel} encountered an error
            </h2>
            <button
              type="button"
              onClick={this.handleReset}
              style={{
                padding: "4px 10px",
                borderRadius: 5,
                border: "1px solid #dc2626",
                background: "#ffffff",
                color: "#991b1b",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Retry Render
            </button>
          </div>

          <p style={{ margin: "0 0 8px", fontSize: 13 }}>{message}</p>

          {import.meta.env.DEV && this.state.errorInfo?.componentStack && (
            <pre
              style={{
                margin: 0,
                padding: 10,
                borderRadius: 6,
                background: "#0f172a",
                color: "#e2e8f0",
                fontSize: 11,
                overflowX: "auto",
              }}
            >
              {this.state.errorInfo.componentStack.trim()}
            </pre>
          )}
        </section>
      );
    }

    return this.props.children;
  }
}