"use client";

import Link from "next/link";
import { getSupabase } from "@/lib/supabase";
import { useApi } from "@/lib/useApi";

export function AppHeader({ title }: { title: string }) {
  // A failed count just hides the badge; the link still works.
  const unread = useApi<{ count: number }>("/alerts/unread-count").data?.count ?? 0;

  return (
    <header className="mb-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{title}</h1>
        <button
          type="button"
          onClick={() => void getSupabase().auth.signOut()}
          className="text-sm text-zinc-500 underline"
        >
          로그아웃
        </button>
      </div>
      <nav className="mt-2 flex gap-4 text-sm text-zinc-600">
        <Link href="/" className="underline">
          보유 종목
        </Link>
        <Link href="/buy" className="underline">
          매수 기록하기
        </Link>
        <Link href="/review" className="underline">
          복기
        </Link>
        <Link href="/alerts" className="underline">
          알림
          {unread > 0 && (
            <span className="ml-1 rounded-full bg-red-500 px-1.5 text-xs text-white no-underline">
              {unread}
            </span>
          )}
        </Link>
      </nav>
    </header>
  );
}
