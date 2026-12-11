// Response/request shapes of the FastAPI backend (api/whypoint/schemas.py).

export type StockHit = { code: string; name: string; market: string };

// GET /stocks/{code}/disclosures item.
export type DisclosureHit = { title: string; date: string; url: string };

export type ReasonPayload = { types: string[]; memo: string | null; source_title: string | null };

export type SellRulePayload = {
  target_price: number | null;
  stop_price: number | null;
  chart_preset: string | null;
  chart_param: number | null;
  notify_on_weaken: boolean;
};

export type BuyPayload = {
  stock_code: string;
  traded_at: string;
  price: number;
  qty: number;
  reason: ReasonPayload | null;
  sell_rule: SellRulePayload | null;
};

export type SellPayload = { traded_at: string; price: number; qty: number; sell_reason: string };

export type ReasonOut = ReasonPayload & {
  version: number;
  status: "keep" | "review";
  created_at: string;
};

export type TradeOut = { side: "buy" | "sell"; traded_at: string; price: number; qty: number };

export type PositionDetail = {
  id: string;
  stock_code: string;
  stock_name: string;
  status: "open" | "closed";
  opened_at: string;
  closed_at: string | null;
  held_qty: number;
  avg_cost: number | null;
  reason: ReasonOut | null;
  reason_versions: number;
  sell_rule: SellRulePayload | null;
  trades: TradeOut[];
  current_price: number | null;
  return_pct: number | null;
};

export type PositionListItem = {
  id: string;
  stock_code: string;
  stock_name: string;
  status: "open" | "closed";
  held_qty: number;
  avg_cost: number | null;
  current_price: number | null;
  return_pct: number | null;
  reason_types: string[];
  reason_memo: string | null;
  reason_status: "keep" | "review" | null;
  has_sell_rule: boolean;
  unread_alerts: number;
};

export type ReviewSummary = {
  review_count: number;
  followed_rate: number | null;
  by_reason_type: {
    type: string;
    count: number;
    avg_return_pct: number;
    avg_holding_days: number;
  }[];
};

// GET /alerts item (api/whypoint/schemas.py AlertOut).
export type AlertItem = {
  id: string;
  position_id: string;
  stock_code: string;
  stock_name: string;
  kind: "price_target" | "price_stop" | "chart" | "disclosure" | "reason_weaken";
  // "close" | "touch" for price alerts; the DART receipt number for disclosures.
  basis: string;
  // The trading day for price alerts; the receipt date for disclosures.
  trade_date: string;
  threshold: number | null;
  observed: number | null;
  close: number | null;
  preset: string | null;
  title: string | null;
  url: string | null;
  label: string | null;
  reason_types: string[];
  reason_memo: string | null;
  created_at: string;
  read_at: string | null;
  quote: string | null;
  user_action: "keep" | "edit_reason" | "edit_rule" | null;
  position_open: boolean;
};
