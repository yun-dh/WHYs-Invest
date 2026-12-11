import { formatDateKR, formatKRW } from "./format";
import type { AlertItem } from "./types";

const MA_DAYS: Record<string, number> = { below_ma20: 20, below_ma60: 60 };

const DART_PREFIX = "https://dart.fss.or.kr/";

/** Only DART links are rendered as the original-document link, whatever the payload says. */
export function isDartUrl(url: string | null): url is string {
  return url !== null && url.startsWith(DART_PREFIX);
}

/**
 * One alert as a fixed-template line of facts: the level, the date, the value that crossed it.
 * Amounts end the phrase so no Korean particle has to follow them. Never advises a trade.
 */
export function alertMessage(a: AlertItem): string {
  const day = formatDateKR(a.trade_date);

  if (a.kind === "disclosure" || a.kind === "reason_weaken") {
    return a.title === null ? `${day} 중요 공시` : `${day} 공시: ${a.title}`;
  }

  const { threshold, observed, close: closePrice } = a;
  if (threshold === null || closePrice === null) return `${day} 알림`;
  const level = formatKRW(threshold);

  if (a.kind === "price_stop" || a.kind === "price_target") {
    if (observed === null) return `${day} 알림`;
    const stop = a.kind === "price_stop";
    if (a.basis === "touch") {
      return `${stop ? "손절가" : "목표가"} ${level} · ${day} ${stop ? "장중 저가" : "장중 고가"} ${formatKRW(observed)} (종가 ${formatKRW(closePrice)})`;
    }
    return stop
      ? `손절가 ${level} · ${day} 종가 ${formatKRW(observed)} (손절가 이하)`
      : `목표가 ${level} · ${day} 종가 ${formatKRW(observed)} (목표가 이상)`;
  }
  const close = `${day} 종가 ${formatKRW(closePrice)}`;
  if (a.preset !== null && a.preset in MA_DAYS) {
    return `${close} · ${MA_DAYS[a.preset]}일 이동평균 ${level} 아래`;
  }
  return `${close} · 평균 매수가 대비 하락 기준 ${level} 이하`;
}

/** The user's recorded response to a reason-weaken alert, or null while it is unanswered. */
export function weakenResponseText(action: AlertItem["user_action"]): string | null {
  if (action === "keep") return "유지함";
  if (action === "edit_reason") return "이유를 고침";
  if (action === "edit_rule") return "팔 조건을 고침";
  return null;
}
