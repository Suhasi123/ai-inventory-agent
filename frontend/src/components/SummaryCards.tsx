import {
  AlertTriangle,
  Layers,
  Package,
  PackageCheck,
  PackageX,
} from "lucide-react";
import type { InventorySummaryResponse } from "../types/inventory";

interface SummaryCardsProps {
  summary: InventorySummaryResponse | null;
  loading: boolean;
  error: string | null;
  disabled: boolean;
  onQuickPrompt: (prompt: string) => void;
}

export function SummaryCards({
  summary,
  loading,
  error,
  disabled,
  onQuickPrompt,
}: SummaryCardsProps) {
  if (error && !summary) {
    return (
      <section className="summary-error-banner" role="alert">
        <span>Unable to load inventory KPIs: {error}</span>
      </section>
    );
  }

  const cards = [
    {
      key: "products",
      label: "Total Products",
      value: summary ? summary.total_products.toLocaleString() : "—",
      meta: summary
        ? `${summary.total_variants} SKUs · ${summary.total_categories} categories`
        : "Loading catalog...",
      tone: "neutral",
      icon: Package,
      prompt: "What product categories do we have?",
    },
    {
      key: "units",
      label: "Total Units",
      value: summary ? summary.total_units.toLocaleString() : "—",
      meta: "Units on hand across SKUs",
      tone: "indigo",
      icon: Layers,
      prompt: null,
    },
    {
      key: "available",
      label: "Available SKUs",
      value: summary ? summary.available_count.toLocaleString() : "—",
      meta: "qty > reorder level",
      tone: "available",
      icon: PackageCheck,
      prompt: "List available products in the Electronics category.",
    },
    {
      key: "low_stock",
      label: "Low Stock SKUs",
      value: summary ? summary.low_stock_count.toLocaleString() : "—",
      meta: "0 < qty <= reorder level",
      tone: "low",
      icon: AlertTriangle,
      prompt: "Show all low-stock or out-of-stock products.",
    },
    {
      key: "out_of_stock",
      label: "Out of Stock SKUs",
      value: summary ? summary.out_of_stock_count.toLocaleString() : "—",
      meta: "qty = 0 (needs restock)",
      tone: "out",
      icon: PackageX,
      prompt: "Show all low-stock or out-of-stock products.",
    },
  ] as const;

  return (
    <section className="summary-grid" aria-label="Inventory Summary">
      {cards.map((card) => {
        const Icon = card.icon;
        const clickable = Boolean(card.prompt) && !disabled;
        return (
          <button
            key={card.key}
            type="button"
            disabled={!clickable}
            onClick={() => card.prompt && onQuickPrompt(card.prompt)}
            className={`summary-card summary-card--${card.tone} ${
              clickable ? "summary-card--clickable" : ""
            } ${loading && !summary ? "summary-card--loading" : ""}`}
            title={card.prompt ? `Ask AI: "${card.prompt}"` : undefined}
          >
            <div className="summary-card-top">
              <span className="summary-card-label">{card.label}</span>
              <span className={`summary-card-icon summary-card-icon--${card.tone}`}>
                <Icon size={18} />
              </span>
            </div>
            <div className="summary-card-value">{card.value}</div>
            <div className="summary-card-meta">{card.meta}</div>
          </button>
        );
      })}
    </section>
  );
}
