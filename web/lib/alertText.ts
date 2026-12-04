import { formatDateKR, formatKRW } from "./format";
import type { AlertItem } from "./types";

const MA_DAYS: Record<string, number> = { below_ma20: 20, below_ma60: 60 };

/**
 * One alert as a fixed-template line of facts: the level, the date, the value that crossed it.
 * Amounts end the phrase so no Korean particle has to follow them. Never advises a trade.
 */
export function alertMessage(a: AlertItem): string {
  const day = formatDateKR(a.trade_date);
  const level = formatKRW(a.threshold);

  if (a.kind === "price_stop") {
    return a.basis === "touch"
      ? `손절가 ${level} · ${day} 장중 저가 ${formatKRW(a.observed)} (종가 ${formatKRW(a.close)})`
      : `손절가 ${level} · ${day} 종가 ${formatKRW(a.observed)} (손절가 이하)`;
  }
  if (a.kind === "price_target") {
    return a.basis === "touch"
      ? `목표가 ${level} · ${day} 장중 고가 ${formatKRW(a.observed)} (종가 ${formatKRW(a.close)})`
      : `목표가 ${level} · ${day} 종가 ${formatKRW(a.observed)} (목표가 이상)`;
  }
  const close = `${day} 종가 ${formatKRW(a.close)}`;
  if (a.preset !== null && a.preset in MA_DAYS) {
    return `${close} · ${MA_DAYS[a.preset]}일 이동평균 ${level} 아래`;
  }
  return `${close} · 평균 매수가 대비 하락 기준 ${level} 이하`;
}
