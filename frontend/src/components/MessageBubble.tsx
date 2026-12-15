import { useState, type ReactNode } from "react";
import { Bot, CheckCircle2, ChevronDown, ChevronRight, User, Wrench, XCircle } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatMessage } from "../types/inventory";

interface MessageBubbleProps {
  message: ChatMessage;
}

function getStockBadgeVariant(text: string): "available" | "low" | "out" | null {
  const normalized = text.trim().toLowerCase().replace(/[_-]+/g, " ");
  if (normalized === "available" || normalized === "in stock") return "available";
  if (normalized === "low stock") return "low";
  if (normalized === "out of stock") return "out";
  return null;
}

function extractPlainText(children: ReactNode): string {
  if (typeof children === "string" || typeof children === "number") {
    return String(children);
  }
  if (Array.isArray(children)) {
    return children.map(extractPlainText).join("");
  }
  return "";
}

export function MessageBubble({ message }: MessageBubbleProps) {
  const [expandedToolIdx, setExpandedToolIdx] = useState<number | null>(null);
  const isUser = message.role === "user";
  const toolsUsed = message.toolsUsed ?? [];

  return (
    <article
      className={`message-row ${isUser ? "message-row--user" : "message-row--assistant"}`}
    >
      <div className={`message-avatar ${isUser ? "avatar--user" : "avatar--assistant"}`}>
        {isUser ? <User size={16} /> : <Bot size={16} />}
      </div>

      <div className={`message-card ${isUser ? "message-card--user" : "message-card--assistant"}`}>
        <div className="message-meta">
          <span className="message-sender">{isUser ? "You" : "StockPilot AI"}</span>
          <span className="message-time">{message.timestamp}</span>
          {message.inventoryMutated && (
            <span className="mutated-badge">Inventory Updated</span>
          )}
        </div>

        {isUser ? (
          <p className="user-message-text">{message.content}</p>
        ) : (
          <div className="markdown-body">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                table: ({ children }) => (
                  <div className="table-scroll">
                    <table>{children}</table>
                  </div>
                ),
                td: ({ children }) => {
                  const text = extractPlainText(children);
                  const badge = getStockBadgeVariant(text);
                  if (badge) {
                    return (
                      <td>
                        <span className={`stock-badge stock-badge--${badge}`}>
                          {text}
                        </span>
                      </td>
                    );
                  }
                  return <td>{children}</td>;
                },
              }}
            >
              {message.content}
            </ReactMarkdown>
          </div>
        )}

        {!isUser && toolsUsed.length > 0 && (
          <div className="mcp-trace-section">
            <div className="mcp-trace-header">
              <Wrench size={13} />
              <span>MCP Tools Used ({toolsUsed.length})</span>
            </div>

            <div className="mcp-tool-pills">
              {toolsUsed.map((tool, index) => {
                const isExpanded = expandedToolIdx === index;
                return (
                  <button
                    key={`${tool.name}-${index}`}
                    type="button"
                    className={`mcp-tool-pill ${
                      tool.is_error ? "mcp-tool-pill--error" : "mcp-tool-pill--ok"
                    } ${isExpanded ? "mcp-tool-pill--active" : ""}`}
                    onClick={() => setExpandedToolIdx(isExpanded ? null : index)}
                    title="Click to inspect MCP arguments and verified result"
                  >
                    {tool.is_error ? (
                      <XCircle size={13} />
                    ) : (
                      <CheckCircle2 size={13} />
                    )}
                    <code>{tool.name}</code>
                    {isExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                  </button>
                );
              })}
            </div>

            {expandedToolIdx !== null && toolsUsed[expandedToolIdx] && (
              <div className="mcp-tool-detail">
                <div className="mcp-tool-detail-block">
                  <span className="mcp-detail-label">Arguments</span>
                  <pre>{JSON.stringify(toolsUsed[expandedToolIdx].arguments, null, 2)}</pre>
                </div>
                <div className="mcp-tool-detail-block">
                  <span className="mcp-detail-label">Verified MCP Response</span>
                  <pre>{JSON.stringify(toolsUsed[expandedToolIdx].result, null, 2)}</pre>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
