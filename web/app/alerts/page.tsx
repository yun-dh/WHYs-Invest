"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { alertMessage, isDartUrl } from "@/lib/alertText";
import { apiFetch } from "@/lib/api";
import { reasonLine } from "@/lib/reasonBadge";
import type { AlertItem } from "@/lib/types";
import { useApi } from "@/lib/useApi";

function AlertRow({ alert }: { alert: AlertItem }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const unread = alert.read_at === null;
  const reason = reasonLine(alert.reason_types, alert.reason_memo);

  async function open() {
    if (busy) return;
    setBusy(true);
    if (unread) {
      // Opening the position matters more than the read mark, so a failed mark doesn't block it.
      await apiFetch(`/alerts/${alert.id}/read`, { method: "POST" }).catch(() => undefined);
    }
    router.push(`/positions/${alert.position_id}`);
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
  const { data, error, loading } = useApi<AlertItem[]>("/alerts");

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader title="알림" />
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
            <AlertRow key={alert.id} alert={alert} />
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
