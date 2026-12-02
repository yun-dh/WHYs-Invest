import { parsePositiveInt } from "./buyForm";
import type { SellPayload } from "./types";

export type SellFormState = { tradedAt: string; price: string; qty: string; sellReason: string };

export type SellFormErrors = Partial<Record<keyof SellFormState, string>>;

export function emptySellForm(today: string, heldQty: number): SellFormState {
  return { tradedAt: today, price: "", qty: String(heldQty), sellReason: "" };
}

export function validateSellForm(
  f: SellFormState,
  ctx: { heldQty: number; firstBuyDate: string; today: string },
): SellFormErrors {
  const errors: SellFormErrors = {};
  const qty = parsePositiveInt(f.qty);

  if (!f.tradedAt) errors.tradedAt = "매도일을 입력하세요";
  else if (f.tradedAt > ctx.today) errors.tradedAt = "미래 날짜는 입력할 수 없어요";
  else if (f.tradedAt < ctx.firstBuyDate) errors.tradedAt = "첫 매수일보다 이전일 수 없어요";

  if (parsePositiveInt(f.price) === null) errors.price = "매도가는 1원 이상의 정수로 입력하세요";

  if (qty === null) errors.qty = "수량은 1주 이상의 정수로 입력하세요";
  else if (qty > ctx.heldQty) errors.qty = `보유 수량(${ctx.heldQty}주)보다 많아요`;

  if (!f.sellReason) errors.sellReason = "판 이유를 선택하세요";
  return errors;
}

export function toSellPayload(f: SellFormState): SellPayload {
  return {
    traded_at: f.tradedAt,
    price: parsePositiveInt(f.price) ?? 0,
    qty: parsePositiveInt(f.qty) ?? 0,
    sell_reason: f.sellReason,
  };
}
