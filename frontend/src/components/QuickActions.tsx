import { Sparkles, Tag } from "lucide-react";
import type { CategorySummary } from "../types/inventory";

interface QuickActionsProps {
  categories: CategorySummary[];
  disabled: boolean;
  onSelectPrompt: (prompt: string) => void;
}

const EXAMPLE_PROMPTS: { label: string; prompt: string }[] = [
  {
    label: "Low & out-of-stock alerts",
    prompt: "Show all low-stock or out-of-stock products.",
  },
  {
    label: "Available Electronics",
    prompt: "List available products in the Electronics category.",
  },
  {
    label: "Check SKU LAP-001",
    prompt: "What is the price and stock quantity of SKU LAP-001?",
  },
  {
    label: "Update LAP-001 stock to 25",
    prompt: "Update the stock quantity of SKU LAP-001 to 25.",
  },
  {
    label: "Add Wireless Mouse (MOU-101)",
    prompt:
      "Add a Wireless Mouse under Electronics with SKU MOU-101, price 1799, and stock quantity 50.",
  },
  {
    label: "List all categories",
    prompt: "What product categories are available?",
  },
];

export function QuickActions({
  categories,
  disabled,
  onSelectPrompt,
}: QuickActionsProps) {
  return (
    <aside className="sidebar-panel" aria-label="Inventory Quick Actions">
      <div className="panel-card">
        <div className="panel-card-header">
          <Sparkles size={16} />
          <h2>Example Prompts</h2>
        </div>
        <p className="panel-card-hint">
          Click any prompt to query or update inventory through Grok + MCP tools.
        </p>
        <div className="prompt-list">
          {EXAMPLE_PROMPTS.map((item) => (
            <button
              key={item.label}
              type="button"
              className="prompt-chip"
              disabled={disabled}
              onClick={() => onSelectPrompt(item.prompt)}
            >
              <span className="prompt-chip-title">{item.label}</span>
              <span className="prompt-chip-text">{item.prompt}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-card-header">
          <Tag size={16} />
          <h2>Categories</h2>
        </div>
        {categories.length === 0 ? (
          <p className="panel-card-hint">No categories loaded yet.</p>
        ) : (
          <div className="category-list">
            {categories.map((cat) => (
              <button
                key={cat.category_id}
                type="button"
                className="category-row"
                disabled={disabled}
                onClick={() =>
                  onSelectPrompt(
                    `Show all products in the ${cat.category_name} category.`
                  )
                }
                title={`Query ${cat.category_name} products`}
              >
                <span className="category-name">{cat.category_name}</span>
                <span className="category-counts">
                  {cat.product_count} prod · {cat.variant_count} SKUs
                </span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="panel-card legend-card">
        <h3>Stock Status Rules</h3>
        <div className="legend-items">
          <div className="legend-row">
            <span className="stock-badge stock-badge--available">Available</span>
            <span>quantity &gt; reorder level</span>
          </div>
          <div className="legend-row">
            <span className="stock-badge stock-badge--low">Low Stock</span>
            <span>0 &lt; quantity &le; reorder level</span>
          </div>
          <div className="legend-row">
            <span className="stock-badge stock-badge--out">Out of Stock</span>
            <span>quantity = 0</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
