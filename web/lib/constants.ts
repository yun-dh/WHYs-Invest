// Mirrors api/whypoint/constants.py — keep both in sync.
export const REASON_TYPES = [
  { value: "earnings", label: "실적·성장성" },
  { value: "contract", label: "계약·사업 소식" },
  { value: "theme", label: "테마" },
  { value: "dividend", label: "배당" },
  { value: "chart", label: "차트 흐름" },
  { value: "recommendation", label: "유튜브·지인 추천" },
  { value: "other", label: "기타" },
] as const;

export const SELL_REASONS = [
  { value: "target_hit", label: "목표가 도달" },
  { value: "reason_weak", label: "이유가 약해짐" },
  { value: "stop", label: "손절" },
  { value: "need_cash", label: "돈이 필요해서" },
  { value: "other", label: "기타" },
] as const;

export const CHART_PRESETS = [
  { value: "below_ma20", label: "종가가 20일선 아래" },
  { value: "below_ma60", label: "종가가 60일선 아래" },
  { value: "drop_pct", label: "매수가 대비 하락률(%)" },
] as const;

export const labelOf = (
  list: readonly { value: string; label: string }[],
  value: string,
): string => list.find((item) => item.value === value)?.label ?? value;
