import { useCallback, useEffect, useState } from "react";
import { AlertCircle, X } from "lucide-react";
import {
  ApiError,
  fetchHealth,
  fetchInventorySummary,
  resetChatSession,
  sendChatMessage,
} from "./api/inventoryApi";
import { ChatInput } from "./components/ChatInput";
import { HeaderBar } from "./components/HeaderBar";
import { MessageList } from "./components/MessageList";
import { QuickActions } from "./components/QuickActions";
import { SummaryCards } from "./components/SummaryCards";
import type {
  ChatMessage,
  HealthResponse,
  InventorySummaryResponse,
} from "./types/inventory";

function formatTime(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function createSessionId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `session-${Date.now()}`;
}

export function App() {
  const [sessionId, setSessionId] = useState<string>(createSessionId);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<InventorySummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [lastFailedPrompt, setLastFailedPrompt] = useState<string | null>(null);

  const loadDashboardData = useCallback(async () => {
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const [healthRes, summaryRes] = await Promise.all([
        fetchHealth(),
        fetchInventorySummary(),
      ]);
      setHealth(healthRes);
      setSummary(summaryRes);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to load dashboard summary.";
      setSummaryError(msg);
    } finally {
      setSummaryLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboardData();
  }, [loadDashboardData]);

  const handleSendMessage = useCallback(
    async (text: string, options?: { skipUserBubble?: boolean }) => {
      const trimmed = text.trim();
      if (!trimmed || chatLoading) return;

      setChatError(null);
      setLastFailedPrompt(null);

      if (!options?.skipUserBubble) {
        const userMessage: ChatMessage = {
          id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role: "user",
          content: trimmed,
          timestamp: formatTime(),
        };
        setMessages((prev) => [...prev, userMessage]);
      }

      setChatLoading(true);
      try {
        const response = await sendChatMessage({
          message: trimmed,
          session_id: sessionId,
        });

        if (response.session_id && response.session_id !== sessionId) {
          setSessionId(response.session_id);
        }

        const assistantMessage: ChatMessage = {
          id: `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role: "assistant",
          content: response.reply,
          timestamp: formatTime(),
          toolsUsed: response.tools_used,
          inventoryMutated: response.inventory_mutated,
        };
        setMessages((prev) => [...prev, assistantMessage]);

        if (response.inventory_mutated) {
          void loadDashboardData();
        }
      } catch (err) {
        const message =
          err instanceof ApiError
            ? err.message
            : "Unexpected error communicating with the backend.";
        setChatError(message);
        setLastFailedPrompt(trimmed);
      } finally {
        setChatLoading(false);
      }
    },
    [chatLoading, loadDashboardData, sessionId]
  );

  const handleResetChat = useCallback(async () => {
    const previousSessionId = sessionId;
    setMessages([]);
    setChatError(null);
    setLastFailedPrompt(null);
    setSessionId(createSessionId());
    try {
      await resetChatSession(previousSessionId);
    } catch {
      // Best-effort server cleanup; client already started a fresh session.
    }
  }, [sessionId]);

  return (
    <div className="app-shell">
      <div className="app-container">
        <HeaderBar
          health={health}
          summaryLoading={summaryLoading}
          chatLoading={chatLoading}
          onRefreshSummary={() => void loadDashboardData()}
          onResetChat={() => void handleResetChat()}
        />

        <SummaryCards
          summary={summary}
          loading={summaryLoading}
          error={summaryError}
          disabled={chatLoading}
          onQuickPrompt={(prompt) => void handleSendMessage(prompt)}
        />

        <main className="workspace-grid">
          <QuickActions
            categories={summary?.categories ?? []}
            disabled={chatLoading}
            onSelectPrompt={(prompt) => void handleSendMessage(prompt)}
          />

          <section className="chat-panel" aria-label="Inventory AI Assistant">
            <div className="chat-panel-header">
              <div>
                <h2>Inventory Assistant</h2>
                <p>
                  Natural-language queries &amp; stock updates executed via MCP tools
                </p>
              </div>
              <span className="session-badge" title={`Session ID: ${sessionId}`}>
                Session active
              </span>
            </div>

            <MessageList messages={messages} loading={chatLoading} />

            {chatError && (
              <div className="chat-error-banner" role="alert">
                <div className="chat-error-content">
                  <AlertCircle size={16} />
                  <span>{chatError}</span>
                </div>
                <div className="chat-error-actions">
                  {lastFailedPrompt && (
                    <button
                      type="button"
                      className="btn-link"
                      onClick={() =>
                        void handleSendMessage(lastFailedPrompt, {
                          skipUserBubble: true,
                        })
                      }
                    >
                      Retry
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn-icon"
                    aria-label="Dismiss error"
                    onClick={() => setChatError(null)}
                  >
                    <X size={15} />
                  </button>
                </div>
              </div>
            )}

            <ChatInput
              disabled={chatLoading}
              onSend={(msg) => void handleSendMessage(msg)}
            />
          </section>
        </main>
      </div>
    </div>
  );
}

export default App;
