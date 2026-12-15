import type {
  ChatRequest,
  ChatResponse,
  HealthResponse,
  InventorySummaryResponse,
  ResetChatResponse,
} from "../types/inventory";

const API_BASE = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
      ...init,
    });
  } catch {
    throw new ApiError(
      "Cannot reach the inventory backend. Ensure FastAPI is running on port 8000.",
      0
    );
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail =
      payload &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof (payload as { detail: unknown }).detail === "string"
        ? (payload as { detail: string }).detail
        : `Request failed with status ${response.status}.`;
    throw new ApiError(detail, response.status);
  }

  return payload as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health", { method: "GET" });
}

export function fetchInventorySummary(): Promise<InventorySummaryResponse> {
  return requestJson<InventorySummaryResponse>("/api/inventory/summary", {
    method: "GET",
  });
}

export function sendChatMessage(body: ChatRequest): Promise<ChatResponse> {
  return requestJson<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function resetChatSession(sessionId: string): Promise<ResetChatResponse> {
  return requestJson<ResetChatResponse>("/api/chat/reset", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId }),
  });
}
