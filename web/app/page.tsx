"use client";

import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/components/AuthGate";
import { PositionCard } from "@/components/PositionCard";
import { useApi } from "@/lib/useApi";
import type { PositionListItem } from "@/lib/types";

function Holdings() {
  const { data, error, loading } = useApi<PositionListItem[]>("/positions");

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
      <AppHeader title="보유 종목" />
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
        <ul className="border-t border-rule">
          {data.map((item) => (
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
