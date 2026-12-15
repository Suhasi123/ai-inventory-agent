import { Boxes, RefreshCw, RotateCcw } from "lucide-react";
import type { HealthResponse } from "../types/inventory";

interface HeaderBarProps {
  health: HealthResponse | null;
  summaryLoading: boolean;
  chatLoading: boolean;
  onRefreshSummary: () => void;
  onResetChat: () => void;
}

export function HeaderBar({
  health,
  summaryLoading,
  chatLoading,
  onRefreshSummary,
  onResetChat,
}: HeaderBarProps) {
  const mcpOnline = Boolean(health?.mcp_connected);
  const grokReady = Boolean(health?.xai_configured);

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="brand-icon" aria-hidden="true">
          <Boxes size={22} />
        </div>
        <div>
          <h1 className="brand-title">StockPilot AI</h1>
          <p className="brand-subtitle">
            AI-powered inventory management	backed by Grok &amp; a live MCP server
          </p>
        </div>
      </div>

      <div className="topbar-controls">
        <div className="status-pills">
          <span
            className={`status-pill ${mcpOnline ? "status-pill--ok" : "status-pill--warn"}`}
            title={
              health
                ? `MCP tools: ${health.discovered_tools.join(", ")}`
                : "Checking MCP status"
            }
          >
            <span className="status-dot" />
            MCP {mcpOnline ? `Connected (${health?.discovered_tools.length ?? 0})` : "Offline"}
          </span>

          <span
            className={`status-pill ${grokReady ? "status-pill--ok" : "status-pill--error"}`}
            title={health?.model ? `Model: ${health.model}` : "Grok configuration"}
          >
            <span className="status-dot" />
            {grokReady ? `Grok (${health?.model ?? "ready"})` : "Grok not configured"}
          </span>
        </div>

        <div className="topbar-buttons">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onRefreshSummary}
            disabled={summaryLoading}
            title="Refresh summary cards via MCP"
          >
            <RefreshCw size={15} className={summaryLoading ? "spin" : ""} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onResetChat}
            disabled={chatLoading}
            title="Start a fresh conversation session"
          >
            <RotateCcw size={15} />
            <span>New Chat</span>
          </button>
        </div>
      </div>
    </header>
  );
}
