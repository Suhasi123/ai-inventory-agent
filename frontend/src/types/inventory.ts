export interface ToolCallSummary {
  name: string;
  arguments: Record<string, unknown>;
  is_error: boolean;
  result: Record<string, unknown>;
}

export interface ChatRequest {
  message: string;
  session_id?: string | null;
}

export interface ChatResponse {
  session_id: string;
  reply: string;
  tools_used: ToolCallSummary[];
  inventory_mutated: boolean;
}

export interface ResetChatResponse {
  status: string;
  session_id: string;
}

export interface HealthResponse {
  status: string;
  mcp_connected: boolean;
  discovered_tools: string[];
  xai_configured: boolean;
  model: string;
}

export interface CategorySummary {
  category_id: number;
  category_name: string;
  product_count: number;
  variant_count: number;
}

export interface InventorySummaryResponse {
  total_categories: number;
  total_products: number;
  total_variants: number;
  total_units: number;
  available_count: number;
  low_stock_count: number;
  out_of_stock_count: number;
  categories: CategorySummary[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  toolsUsed?: ToolCallSummary[];
  inventoryMutated?: boolean;
}
