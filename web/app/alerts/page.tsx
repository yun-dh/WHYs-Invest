"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { PushToggle } from "@/components/PushToggle";
import { alertMessage, isDartUrl, weakenResponseText } from "@/lib/alertText";
import { apiFetch } from "@/lib/api";
import { reasonLine } from "@/lib/reasonBadge";
import type { AlertItem } from "@/lib/types";
import { useApi } from "@/lib/useApi";

function AlertRow({ alert, reload }: { alert: AlertItem; reload: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const unread = alert.read_at === null;
  const reason = reasonLine(alert.reason_types, alert.reason_memo);

  async function open(query = "") {
    if (busy) return;
    setBusy(true);
    if (unread) {
      // Opening the position matters more than the read mark, so a failed mark doesn't block it.
      await apiFetch(`/alerts/${alert.id}/read`, { method: "POST" }).catch(() => undefined);
    }
    router.push(`/positions/${alert.position_id}${query}`);
  }

  async function keep() {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      await apiFetch(`/alerts/${alert.id}/action`, { method: "POST", body: JSON.stringify({ action: "keep" }) });
      reload();
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  if (alert.kind === "reason_weaken") {
    const response = weakenResponseText(alert.user_action);
    const btn = "rounded-sm border border-rule px-3 py-1.5 text-xs disabled:opacity-50";
    return (
      <li className="border-b border-rule pt-4 pb-3">
        <button type="button" onClick={() => void open()} className="w-full text-left">
          <div className="flex items-center gap-2">
            {unread && <span className="h-2 w-2 bg-ink" aria-label="안 읽음" />}
            <span className={unread ? "font-semibold" : ""}>{alert.stock_name}</span>
            <span className="text-xs text-muted">{alert.stock_code}</span>
            <span className="text-xs text-muted">산 이유를 약하게 할 수 있음</span>
          </div>
          <p className="mt-1 text-sm">{alertMessage(alert)}</p>
          {reason && (
            <p className="mt-2 font-serif text-[15px] leading-relaxed">
              <span className={unread ? "marked" : undefined}>{reason}</span>
            </p>
          )}
          {alert.quote && <p className="mt-2 text-sm text-muted">{`“${alert.quote}”`}</p>}
        </button>
        {response ? (
          <p className="mt-2 text-xs text-muted">{response}</p>
        ) : (
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {isDartUrl(alert.url) && (
              <a
                href={alert.url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-xs text-muted underline underline-offset-2"
              >
                공시 원문 보기 (DART)
              </a>
            )}
            <button type="button" disabled={busy} onClick={() => void keep()} className={`${btn} bg-ink text-paper`}>
              이유 유지
            </button>
            {alert.position_open && (
              <>
                <button type="button" disabled={busy} onClick={() => void open("?edit=reason")} className={btn}>
                  이유 고치기
                </button>
                <button type="button" disabled={busy} onClick={() => void open("?edit=sell-rule")} className={btn}>
                  팔 조건 고치기
                </button>
              </>
            )}
          </div>
        )}
        {failed && <p className="mt-1 text-xs text-up">저장하지 못했어요. 다시 시도해 주세요.</p>}
      </li>
    );
  }

  return (
    <li>
      <button
        type="button"
        onClick={() => void open()}
        className="w-full border-b border-rule pt-4 pb-3 text-left"
      >
        <div className="flex items-center gap-2">
          {unread && <span className="h-2 w-2 bg-ink" aria-label="안 읽음" />}
          <span className={unread ? "font-semibold" : ""}>{alert.stock_name}</span>
          <span className="text-xs text-muted">{alert.stock_code}</span>
          {alert.kind === "disclosure" && (
            <span className="text-xs text-muted">
              {alert.label ? `중요 공시 · ${alert.label}` : "중요 공시"}
            </span>
          )}
        </div>
        <p className="mt-1 text-sm">{alertMessage(alert)}</p>
        {reason && (
          <p className="mt-2 font-serif text-[15px] leading-relaxed">
            <span className={unread ? "marked" : undefined}>{reason}</span>
          </p>
        )}
      </button>
      {alert.kind === "disclosure" && isDartUrl(alert.url) && (
        <a
          href={alert.url}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-1 inline-block text-xs text-muted underline underline-offset-2"
        >
          공시 원문 보기 (DART)
        </a>
      )}
    </li>
  );
}

function AlertsPage() {
  const { data, error, loading, reload } = useApi<AlertItem[]>("/alerts");

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader />
      <PushToggle />
      {loading && <p className="text-sm text-muted">불러오는 중…</p>}
      {error && <p className="text-sm text-up">{error}</p>}
      {data && data.length === 0 && (
        <p className="border-y border-rule py-8 text-center text-sm text-muted">
          아직 알림이 없어요.
        </p>
      )}
      {data && data.length > 0 && (
        <ul className="border-t border-rule">
          {data.map((alert) => (
            <AlertRow key={alert.id} alert={alert} reload={reload} />
          ))}
        </ul>
      )}
      <p className="mt-4 text-xs text-muted">
        가격 알림은 직전 거래일 일봉(종가·장중 고가·저가) 기준으로 매일 아침 확인해요. 중요 공시는
        아침·저녁 실행 때 모아서 확인해요.
      </p>
    </main>
  );
}

export default function Page() {
  return (
    <AuthGate>
      <AlertsPage />
    </AuthGate>
  );
}
