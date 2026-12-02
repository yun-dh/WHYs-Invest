"use client";

import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { REASON_TYPES, labelOf } from "@/lib/constants";
import { formatPct, formatRate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { ReviewSummary } from "@/lib/types";

function Review() {
  const { data, error, loading } = useApi<ReviewSummary>("/reviews/summary");

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader title="복기" />
      {loading && <p className="text-sm text-zinc-500">불러오는 중…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data && data.review_count === 0 && (
        <p className="rounded-xl border border-dashed border-zinc-300 p-6 text-center text-sm text-zinc-600">
          아직 전량 매도한 종목이 없어요. 한 종목을 모두 판 뒤에 이유별 성과가 여기에 쌓여요.
        </p>
      )}
      {data && data.review_count > 0 && (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-zinc-200 p-4">
              <div className="text-xs text-zinc-500">복기한 종목</div>
              <div className="text-2xl font-semibold">{data.review_count}개</div>
            </div>
            <div className="rounded-xl border border-zinc-200 p-4">
              <div className="text-xs text-zinc-500">처음 정한 조건대로 판 비율</div>
              <div className="text-2xl font-semibold">{formatRate(data.followed_rate)}</div>
            </div>
          </div>

          <section>
            <h2 className="mb-2 text-sm font-medium text-zinc-700">산 이유별 성과</h2>
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-zinc-500">
                <tr>
                  <th className="py-1 font-normal">이유</th>
                  <th className="py-1 text-right font-normal">건수</th>
                  <th className="py-1 text-right font-normal">평균 수익률</th>
                  <th className="py-1 text-right font-normal">평균 보유</th>
                </tr>
              </thead>
              <tbody>
                {data.by_reason_type.map((row) => (
                  <tr key={row.type} className="border-t border-zinc-100">
                    <td className="py-2">
                      {row.type === "none" ? "이유 없음" : labelOf(REASON_TYPES, row.type)}
                    </td>
                    <td className="py-2 text-right">{row.count}</td>
                    <td className="py-2 text-right">{formatPct(row.avg_return_pct)}</td>
                    <td className="py-2 text-right">{Math.round(row.avg_holding_days)}일</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-zinc-500">
              이유를 여러 개 고른 종목은 각 이유에 한 번씩 포함돼요.
            </p>
          </section>
        </div>
      )}
    </main>
  );
}

export default function ReviewPage() {
  return (
    <AuthGate>
      <Review />
    </AuthGate>
  );
}
