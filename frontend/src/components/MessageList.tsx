import { useEffect, useRef } from "react";
import { Bot, Loader2 } from "lucide-react";
import type { ChatMessage } from "../types/inventory";
import { MessageBubble } from "./MessageBubble";

interface MessageListProps {
  messages: ChatMessage[];
  loading: boolean;
}

export function MessageList({ messages, loading }: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  return (
    <div className="message-list" role="log" aria-live="polite">
      {messages.length === 0 ? (
        <div className="empty-chat-state">
          <div className="empty-chat-icon">
            <Bot size={28} />
          </div>
          <h2>Ask anything about your inventory</h2>
          <p>
            Query SKUs, check low-stock alerts, update stock quantities, or add new
            products with variants. Every operation runs through your MCP server and
            verifies the persisted SQLite result.
          </p>
        </div>
      ) : (
        messages.map((msg) => <MessageBubble key={msg.id} message={msg} />)
      )}

      {loading && (
        <div className="message-row message-row--assistant">
          <div className="message-avatar avatar--assistant">
            <Bot size={16} />
          </div>
          <div className="message-card message-card--assistant loading-card">
            <Loader2 size={16} className="spin" />
            <span>Grok is querying MCP inventory tools...</span>
          </div>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}
