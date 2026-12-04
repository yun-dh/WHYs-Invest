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
        className={`w-full rounded-xl border p-4 text-left ${
          unread ? "border-zinc-900 bg-zinc-50" : "border-zinc-200"
        }`}
      >
        <div className="flex items-center gap-2">
          {unread && <span className="h-2 w-2 rounded-full bg-red-500" aria-label="안 읽음" />}
          <span className="font-medium">{alert.stock_name}</span>
          <span className="text-xs text-zinc-500">{alert.stock_code}</span>
          {alert.kind === "disclosure" && (
            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
              {alert.label ? `중요 공시 · ${alert.label}` : "중요 공시"}
            </span>
          )}
        </div>
        <p className="mt-1 text-sm text-zinc-800">{alertMessage(alert)}</p>
        {reason && <p className="mt-1 text-xs text-zinc-500">산 이유: {reason}</p>}
      </button>
      {alert.kind === "disclosure" && isDartUrl(alert.url) && (
        <a
          href={alert.url}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-1 inline-block px-1 text-xs text-zinc-600 underline"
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
      {loading && <p className="text-sm text-zinc-500">불러오는 중…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data && data.length === 0 && (
        <p className="rounded-xl border border-dashed border-zinc-300 p-6 text-center text-sm text-zinc-500">
          아직 알림이 없어요.
        </p>
      )}
      {data && data.length > 0 && (
        <ul className="flex flex-col gap-3">
          {data.map((alert) => (
            <AlertRow key={alert.id} alert={alert} />
          ))}
        </ul>
      )}
      <p className="mt-4 text-xs text-zinc-500">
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
