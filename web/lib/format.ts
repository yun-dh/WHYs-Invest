export function formatKRW(n: number | null): string {
  return n === null ? "-" : `${n.toLocaleString("ko-KR")}원`;
}

export function formatPct(p: number | null): string {
  if (p === null) return "-";
  const rounded = p.toFixed(1);
  if (Number(rounded) === 0) return "0.0%";
  return `${p > 0 ? "+" : ""}${rounded}%`;
}

export function formatDateKR(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  return `${year}년 ${month}월 ${day}일`;
}

/** A 0..1 fraction as a whole-number percent. */
export function formatRate(rate: number | null): string {
  return rate === null ? "-" : `${Math.round(rate * 100)}%`;
}
