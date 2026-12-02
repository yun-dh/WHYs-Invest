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
      {loading && <p className="text-sm text-zinc-500">불러오는 중…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data && data.length === 0 && (
        <p className="rounded-xl border border-dashed border-zinc-300 p-6 text-center text-sm text-zinc-600">
          아직 기록한 종목이 없어요.{" "}
          <Link href="/buy" className="underline">
            첫 매수를 기록해 보세요
          </Link>
        </p>
      )}
      {data && data.length > 0 && (
        <ul className="flex flex-col gap-3">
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
