"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { ReasonFields } from "@/components/ReasonFields";
import { returnColor } from "@/components/PositionCard";
import { SellForm } from "@/components/SellForm";
import { SellRuleFields } from "@/components/SellRuleFields";
import { ApiError, apiFetch } from "@/lib/api";
import { buildSellRule, fieldsFromRule, type SellRuleFieldsState } from "@/lib/buyForm";
import { parseEditParam } from "@/lib/editParam";
import { formatDateKR, formatKRW, formatPct } from "@/lib/format";
import { reasonBadge, reasonLine, toReasonPayload } from "@/lib/reasonBadge";
import { describeSellRule } from "@/lib/sellRuleText";
import type { PositionDetail } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const TONES = {
  ok: "bg-white text-ink",
  warn: "bg-marker text-ink",
  muted: "bg-white text-muted",
} as const;

function Card({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rounded-sm border border-rule p-4">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-medium text-ink">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Detail({ position, reload }: { position: PositionDetail; reload: () => void }) {
  const router = useRouter();
  const open = position.status === "open";
  const edit = parseEditParam(useSearchParams().get("edit"));
  // Initial state only: the ?edit= link opens an editor once, never again after cancel or save.
  const [reasonEdit, setReasonEdit] = useState<{ types: string[]; memo: string } | null>(
    open && edit === "reason" ? { types: position.reason?.types ?? [], memo: position.reason?.memo ?? "" } : null,
  );
  const [ruleEdit, setRuleEdit] = useState<SellRuleFieldsState | null>(
    open && edit === "sell-rule" ? fieldsFromRule(position.sell_rule) : null,
  );
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const reason = position.reason;
  const badge = reasonBadge(reason?.status ?? null, reason !== null);
  const firstBuyDate = position.trades.find((t) => t.side === "buy")?.traded_at ?? position.opened_at;

  async function run(action: () => Promise<unknown>, after: () => void) {
    setError(null);
    try {
      await action();
      after();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "저장하지 못했어요.");
    }
  }

  function saveReason() {
    if (!reasonEdit) return;
    if (reasonEdit.types.length === 0) {
      setError("이유 유형을 하나 이상 선택하세요");
      return;
    }
    void run(
      () =>
        apiFetch(`/positions/${position.id}/reason`, {
          method: "PUT",
          body: JSON.stringify(toReasonPayload(reasonEdit, reason?.source_title ?? null)),
        }),
      () => {
        setReasonEdit(null);
        reload();
      },
    );
  }

  function saveRule() {
    if (!ruleEdit) return;
    void run(
      () =>
        apiFetch(`/positions/${position.id}/sell-rule`, {
          method: "PUT",
          body: JSON.stringify(buildSellRule(ruleEdit)),
        }),
      () => {
        setRuleEdit(null);
        reload();
      },
    );
  }

  function remove() {
    if (!window.confirm("이 종목의 기록(거래, 이유, 팔 조건)을 모두 삭제할까요? 되돌릴 수 없어요.")) return;
    void run(
      () => apiFetch(`/positions/${position.id}`, { method: "DELETE" }),
      () => router.push("/"),
    );
  }

  async function undoLast() {
    if (!window.confirm("가장 마지막 거래 기록을 취소할까요? 잘못 입력한 거래를 바로잡을 때 쓰세요.")) return;
    setError(null);
    setNotice(null);
    try {
      const result = await apiFetch<PositionDetail | undefined>(
        `/positions/${position.id}/trades/last`,
        { method: "DELETE" },
      );
      // 204: that was the only trade, so the whole position is gone.
      if (result === undefined) router.push("/");
      else reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "취소하지 못했어요.");
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title={`${position.stock_name} (${position.stock_code})${open ? "" : " · 청산됨"}`}>
        <dl className="grid grid-cols-2 gap-y-2 text-sm">
          <dt className="text-muted">보유 수량</dt>
          <dd className="text-right">{position.held_qty}주</dd>
          <dt className="text-muted">평균 매수가</dt>
          <dd className="text-right">{formatKRW(position.avg_cost && Math.round(position.avg_cost))}</dd>
          {open && (
            <>
              <dt className="text-muted">현재가</dt>
              <dd className="text-right">
                {position.current_price === null ? "시세를 불러오지 못했어요" : formatKRW(position.current_price)}
              </dd>
              <dt className="text-muted">수익률</dt>
              <dd className={`text-right font-medium ${returnColor(position.return_pct)}`}>
                {formatPct(position.return_pct)}
              </dd>
            </>
          )}
        </dl>
      </Card>

      <Card
        title={`산 이유${reason ? ` · ${position.reason_versions}번째 기록` : ""}`}
        action={
          open && !reasonEdit ? (
            <button
              type="button"
              className="text-sm text-muted underline"
              onClick={() => setReasonEdit({ types: reason?.types ?? [], memo: reason?.memo ?? "" })}
            >
              {reason ? "이유 고치기" : "이유 추가하기"}
            </button>
          ) : undefined
        }
      >
        {reasonEdit ? (
          <div className="flex flex-col gap-3">
            <ReasonFields
              types={reasonEdit.types}
              memo={reasonEdit.memo}
              onChange={(p) =>
                setReasonEdit({
                  types: p.reasonTypes ?? reasonEdit.types,
                  memo: p.memo ?? reasonEdit.memo,
                })
              }
            />
            <div className="flex gap-2">
              <button type="button" onClick={saveReason} className="rounded-sm bg-ink px-4 py-2 text-sm text-paper">
                저장
              </button>
              <button type="button" onClick={() => setReasonEdit(null)} className="rounded-sm border border-muted/50 px-4 py-2 text-sm">
                취소
              </button>
            </div>
            <p className="text-xs text-muted">이전 이유는 기록으로 남고, 새 이유가 현재 이유가 돼요.</p>
          </div>
        ) : reason ? (
          <div className="flex items-center gap-2 text-sm">
            <span className={`rounded-full px-2 py-0.5 text-xs ${TONES[badge.tone]}`}>{badge.label}</span>
            <span>{reasonLine(reason.types, reason.memo)}</span>
          </div>
        ) : (
          <p className="text-sm text-muted">아직 적어 둔 이유가 없어요.</p>
        )}
      </Card>

      <Card
        title="팔 조건"
        action={
          open && !ruleEdit ? (
            <button
              type="button"
              className="text-sm text-muted underline"
              onClick={() => setRuleEdit(fieldsFromRule(position.sell_rule))}
            >
              팔 조건 고치기
            </button>
          ) : undefined
        }
      >
        {ruleEdit ? (
          <div className="flex flex-col gap-3">
            <SellRuleFields
              {...ruleEdit}
              errors={{}}
              onChange={(p) => setRuleEdit({ ...ruleEdit, ...p })}
            />
            <div className="flex gap-2">
              <button type="button" onClick={saveRule} className="rounded-sm bg-ink px-4 py-2 text-sm text-paper">
                저장
              </button>
              <button type="button" onClick={() => setRuleEdit(null)} className="rounded-sm border border-muted/50 px-4 py-2 text-sm">
                취소
              </button>
            </div>
          </div>
        ) : (
          <ul className="list-disc pl-5 text-sm text-ink">
            {describeSellRule(position.sell_rule).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="거래 내역">
        <ul className="divide-y divide-rule text-sm">
          {position.trades.map((t, i) => (
            <li key={i} className="flex justify-between py-2">
              <span>
                {formatDateKR(t.traded_at)} · {t.side === "buy" ? "매수" : "매도"}
              </span>
              <span>
                {formatKRW(t.price)} × {t.qty}주
              </span>
            </li>
          ))}
        </ul>
        <button type="button" onClick={() => void undoLast()} className="mt-2 text-sm text-muted underline">
          마지막 거래 취소
        </button>
      </Card>

      {open && (
        <details key={position.trades.length} className="rounded-sm border border-rule p-4">
          <summary className="cursor-pointer text-sm text-muted">매도 기록 남기기</summary>
          <div className="mt-3">
            <SellForm
              positionId={position.id}
              heldQty={position.held_qty}
              firstBuyDate={firstBuyDate}
              onDone={() => {
                setNotice("매도를 기록했어요.");
                reload();
              }}
            />
          </div>
        </details>
      )}

      {notice && <p className="text-sm text-ink font-semibold">{notice}</p>}
      {error && <p className="text-sm text-up">{error}</p>}

      <button type="button" onClick={remove} className="self-start text-sm text-muted underline">
        이 종목 기록 삭제
      </button>
    </div>
  );
}

function PositionPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useApi<PositionDetail>(`/positions/${id}`);

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader />
      {loading && <p className="text-sm text-muted">불러오는 중…</p>}
      {error && <p className="text-sm text-up">{error}</p>}
      {data && (
        <Suspense>
          <Detail position={data} reload={reload} />
        </Suspense>
      )}
    </main>
  );
}

export default function Page() {
  return (
    <AuthGate>
      <PositionPage />
    </AuthGate>
  );
}
