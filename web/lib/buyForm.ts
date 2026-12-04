import type { BuyPayload, SellRulePayload } from "./types";

export type BuyFormState = {
  stock: { code: string; name: string } | null;
  tradedAt: string;
  price: string;
  qty: string;
  later: boolean; // "나중에 하기": record the purchase only, skip reason and sell rule
  reasonTypes: string[];
  memo: string;
  sourceTitle: string; // a recent disclosure title picked as the reason ("" = none)
  targetPrice: string;
  stopPrice: string;
  chartPreset: string;
  chartParam: string;
  notifyOnWeaken: boolean;
};

export function todayLocal(): string {
  const d = new Date();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${month}-${day}`;
}

export function emptyBuyForm(today: string = todayLocal()): BuyFormState {
  return {
    stock: null,
    tradedAt: today,
    price: "",
    qty: "",
    later: false,
    reasonTypes: [],
    memo: "",
    sourceTitle: "",
    targetPrice: "",
    stopPrice: "",
    chartPreset: "",
    chartParam: "",
    notifyOnWeaken: true,
  };
}

/** Whole positive number, thousands separators allowed. Anything else is null. */
export function parsePositiveInt(text: string): number | null {
  const cleaned = text.replace(/[,\s]/g, "");
  if (!/^\d+$/.test(cleaned)) return null;
  const value = Number(cleaned);
  return value > 0 ? value : null;
}

export type BuyFormErrors = Partial<
  Record<
    "stock" | "tradedAt" | "price" | "qty" | "reasonTypes" | "targetPrice" | "stopPrice" | "chartParam",
    string
  >
>;

export function validateBuyForm(f: BuyFormState, today: string = todayLocal()): BuyFormErrors {
  const errors: BuyFormErrors = {};

  if (!f.stock) errors.stock = "종목을 선택하세요";
  if (!f.tradedAt) errors.tradedAt = "매수일을 입력하세요";
  else if (f.tradedAt > today) errors.tradedAt = "미래 날짜는 입력할 수 없어요";
  if (parsePositiveInt(f.price) === null) errors.price = "매수가는 1원 이상의 정수로 입력하세요";
  if (parsePositiveInt(f.qty) === null) errors.qty = "수량은 1주 이상의 정수로 입력하세요";

  if (f.later) return errors;

  if (f.reasonTypes.length === 0 && (f.memo.trim() !== "" || f.sourceTitle !== "")) {
    errors.reasonTypes = "이유 유형을 하나 이상 선택하세요";
  }
  if (f.targetPrice.trim() !== "" && parsePositiveInt(f.targetPrice) === null) {
    errors.targetPrice = "목표가는 1원 이상의 정수로 입력하세요";
  }
  if (f.stopPrice.trim() !== "" && parsePositiveInt(f.stopPrice) === null) {
    errors.stopPrice = "손절가는 1원 이상의 정수로 입력하세요";
  }
  if (f.chartPreset === "drop_pct" && parsePositiveInt(f.chartParam) === null) {
    errors.chartParam = "하락률(%)을 입력하세요";
  }
  return errors;
}

function optionalInt(text: string): number | null {
  return text.trim() === "" ? null : parsePositiveInt(text);
}

export type SellRuleFieldsState = Pick<
  BuyFormState,
  "targetPrice" | "stopPrice" | "chartPreset" | "chartParam" | "notifyOnWeaken"
>;

export function fieldsFromRule(rule: SellRulePayload | null): SellRuleFieldsState {
  return {
    targetPrice: rule?.target_price?.toString() ?? "",
    stopPrice: rule?.stop_price?.toString() ?? "",
    chartPreset: rule?.chart_preset ?? "",
    chartParam: rule?.chart_param?.toString() ?? "",
    notifyOnWeaken: rule?.notify_on_weaken ?? true,
  };
}

export function buildSellRule(f: SellRuleFieldsState): SellRulePayload {
  return {
    target_price: optionalInt(f.targetPrice),
    stop_price: optionalInt(f.stopPrice),
    chart_preset: f.chartPreset || null,
    chart_param: f.chartPreset === "drop_pct" ? optionalInt(f.chartParam) : null,
    notify_on_weaken: f.notifyOnWeaken,
  };
}

/** For a new purchase: no rule at all when the user left everything at its default. */
export function toSellRulePayload(f: BuyFormState): SellRulePayload | null {
  const rule = buildSellRule(f);
  const untouched =
    rule.target_price === null &&
    rule.stop_price === null &&
    rule.chart_preset === null &&
    rule.notify_on_weaken;
  return untouched ? null : rule;
}

export function toBuyPayload(f: BuyFormState): BuyPayload {
  const hasReason = !f.later && f.reasonTypes.length > 0;
  return {
    stock_code: f.stock?.code ?? "",
    traded_at: f.tradedAt,
    price: parsePositiveInt(f.price) ?? 0,
    qty: parsePositiveInt(f.qty) ?? 0,
    reason: hasReason
      ? {
          types: f.reasonTypes,
          memo: f.memo.trim() || null,
          source_title: f.sourceTitle || null,
        }
      : null,
    sell_rule: f.later ? null : toSellRulePayload(f),
  };
}
