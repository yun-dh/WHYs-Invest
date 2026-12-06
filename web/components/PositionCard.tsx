import Link from "next/link";
import { formatKRW, formatPct } from "@/lib/format";
import { reasonBadge, reasonLine } from "@/lib/reasonBadge";
import type { PositionListItem } from "@/lib/types";

// Korean market convention: red = up, blue = down.
export function returnColor(pct: number | null): string {
  if (pct === null || pct === 0) return "text-muted";
  return pct > 0 ? "text-up" : "text-down";
}

// 이유가 본문, 가격·수익률은 여백 주석. "다시 볼 필요"일 때만 형광펜.
export function PositionCard({ item }: { item: PositionListItem }) {
  const hasReason = item.reason_types.length > 0;
  const badge = reasonBadge(item.reason_status, hasReason);
  // 읽지 않은 알림이 있으면 형광펜: 이 종목에 건드려진 사실이 있다는 표시.
  const flagged = item.reason_status === "review" || item.unread_alerts > 0;

  return (
    <Link
      href={`/positions/${item.id}`}
      className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 rounded-sm border border-rule bg-white px-4 py-3"
    >
      <div className="font-semibold">
        {item.stock_name} <span className="text-xs font-normal text-muted">{item.stock_code}</span>
      </div>
      <div className={`text-right font-semibold ${returnColor(item.return_pct)}`}>
        {formatPct(item.return_pct)}
      </div>
      <p className="line-clamp-2 font-serif text-[15px] leading-relaxed">
        {hasReason ? (
          <span className={flagged ? "marked" : undefined}>
            {reasonLine(item.reason_types, item.reason_memo)}
          </span>
        ) : (
          <span className="text-muted">이유를 추가해 보세요</span>
        )}
      </p>
      <div className="text-right text-xs text-muted">
        {item.current_price === null ? "시세 없음" : formatKRW(item.current_price)}
      </div>
      <div className="col-span-2 text-xs text-muted">
        {item.held_qty}주 · 평균 {formatKRW(item.avg_cost && Math.round(item.avg_cost))}
        {hasReason && badge.tone === "warn" && " · 다시 볼 필요"}
        {item.unread_alerts > 0 && ` · 새 알림 ${item.unread_alerts}건`}
      </div>
    </Link>
  );
}
