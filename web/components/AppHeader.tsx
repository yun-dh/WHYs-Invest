"use client";

import Link from "next/link";
import { getSupabase } from "@/lib/supabase";

export function AppHeader({ title }: { title: string }) {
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
      </nav>
    </header>
  );
}
