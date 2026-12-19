"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { PositionCard } from "@/components/PositionCard";
import { shouldReseed, useIsDemo } from "@/lib/demo";
import { apiFetch } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import type { PositionListItem } from "@/lib/types";

// 건드려진 종목을 위로 올린다. 같은 그룹 안에서는 API 순서를 그대로 둔다.
const isFlagged = (i: PositionListItem) => i.reason_status === "review" || i.unread_alerts > 0;

function Holdings() {
  const { data, error, loading, reload } = useApi<PositionListItem[]>("/positions");
  const demo = useIsDemo();
  const tried = useRef(false);

  // 정리 뒤에도 토큰이 살아 있는 데모 세션: 빈 목록이면 한 번만 다시 시드한다.
  useEffect(() => {
    if (!data || !shouldReseed(demo, data.length, tried.current)) return;
    tried.current = true;
    apiFetch("/demo/seed", { method: "POST" }).then(reload, () => {});
  }, [data, demo, reload]);

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader />
      {loading && <p className="text-sm text-muted">불러오는 중…</p>}
      {error && <p className="text-sm text-up">{error}</p>}
      {data && data.length === 0 && (
        <p className="border-y border-rule py-8 text-center text-sm text-muted">
          아직 기록한 종목이 없어요.{" "}
          <Link href="/buy" className="underline underline-offset-2">
            첫 매수를 기록해 보세요
          </Link>
        </p>
      )}
      {data && data.length > 0 && (
        <ul className="flex flex-col gap-2">
          {[...data]
            .sort((a, b) => Number(isFlagged(b)) - Number(isFlagged(a)))
            .map((item) => (
            <li key={item.id}>
              <PositionCard item={item} />
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

export default function Home() {
  return (
    <AuthGate>
      <Holdings />
    </AuthGate>
  );
}
