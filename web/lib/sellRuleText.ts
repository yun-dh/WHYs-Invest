import { CHART_PRESETS, labelOf } from "./constants";
import { formatKRW } from "./format";
import type { SellRulePayload } from "./types";

export function describeSellRule(rule: SellRulePayload | null): string[] {
  if (rule === null) return ["설정한 팔 조건이 없어요"];

  const lines = [
    rule.notify_on_weaken ? "산 이유가 약해지면 알림" : "산 이유가 약해져도 알리지 않음",
  ];
  if (rule.target_price !== null) lines.push(`목표가 ${formatKRW(rule.target_price)}`);
  if (rule.stop_price !== null) lines.push(`손절가 ${formatKRW(rule.stop_price)}`);
  if (rule.chart_preset !== null) {
    const label = labelOf(CHART_PRESETS, rule.chart_preset);
    lines.push(rule.chart_param !== null ? `${label} ${rule.chart_param}%` : label);
  }
  return lines;
}
