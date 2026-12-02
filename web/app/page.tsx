"use client";

import { AuthGate } from "@/components/AuthGate";
import { getSupabase } from "@/lib/supabase";

export default function Home() {
  return (
    <AuthGate>
      <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold">보유 종목</h1>
          <button
            type="button"
            onClick={() => void getSupabase().auth.signOut()}
            className="text-sm text-zinc-500 underline"
          >
            로그아웃
          </button>
        </div>
      </main>
    </AuthGate>
  );
}
