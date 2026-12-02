import Link from "next/link";
import { formatKRW, formatPct } from "@/lib/format";
import { reasonBadge, reasonLine } from "@/lib/reasonBadge";
import type { PositionListItem } from "@/lib/types";

const TONES = {
  ok: "bg-emerald-50 text-emerald-700",
  warn: "bg-amber-50 text-amber-700",
  muted: "bg-zinc-100 text-zinc-500",
} as const;

// Korean market convention: red = up, blue = down.
export function returnColor(pct: number | null): string {
  if (pct === null || pct === 0) return "text-zinc-500";
  return pct > 0 ? "text-red-600" : "text-blue-600";
}

export function PositionCard({ item }: { item: PositionListItem }) {
  const hasReason = item.reason_types.length > 0;
  const badge = reasonBadge(item.reason_status, hasReason);

  return (
    <Link
      href={`/positions/${item.id}`}
      className="block rounded-xl border border-zinc-200 p-4 hover:bg-zinc-50"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-medium">{item.stock_name}</div>
          <div className="text-xs text-zinc-500">
            {item.stock_code} · {item.held_qty}주 · 평균 {formatKRW(item.avg_cost && Math.round(item.avg_cost))}
          </div>
        </div>
        <div className="text-right">
          <div className={`font-medium ${returnColor(item.return_pct)}`}>{formatPct(item.return_pct)}</div>
          <div className="text-xs text-zinc-500">
            {item.current_price === null ? "시세를 불러오지 못했어요" : formatKRW(item.current_price)}
          </div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-2 text-sm">
        <span className={`rounded-full px-2 py-0.5 text-xs ${TONES[badge.tone]}`}>{badge.label}</span>
        <span className="truncate text-zinc-600">
          {hasReason ? reasonLine(item.reason_types, item.reason_memo) : "이유를 추가해 보세요"}
        </span>
      </div>
    </Link>
  );
}
