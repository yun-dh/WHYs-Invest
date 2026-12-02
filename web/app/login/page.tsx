"use client";

import { useState, type FormEvent } from "react";
import { getSupabase } from "@/lib/supabase";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function signInWithGoogle() {
    setError(null);
    const { error } = await getSupabase().auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin },
    });
    if (error) setError(error.message);
  }

  async function sendMagicLink(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    const { error } = await getSupabase().auth.signInWithOtp({
      email,
      options: { emailRedirectTo: window.location.origin },
    });
    if (error) setError(error.message);
    else setMessage("메일로 로그인 링크를 보냈어요. 메일함을 확인해 주세요.");
  }

  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 px-6 pb-16">
      <div>
        <h1 className="text-2xl font-semibold">Why:Point</h1>
        <p className="mt-1 text-sm text-zinc-600">
          산 이유를 적어 두고, 그 이유가 흔들릴 때를 챙겨 보세요.
        </p>
      </div>

      <button
        type="button"
        onClick={signInWithGoogle}
        className="rounded-lg bg-zinc-900 px-4 py-3 text-sm font-medium text-white"
      >
        Google로 계속하기
      </button>

      <form onSubmit={sendMagicLink} className="flex flex-col gap-2">
        <label htmlFor="email" className="text-sm text-zinc-600">
          또는 이메일로 로그인 링크 받기
        </label>
        <input
          id="email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="rounded-lg border border-zinc-300 px-3 py-2 text-sm"
          placeholder="you@example.com"
        />
        <button type="submit" className="rounded-lg border border-zinc-300 px-4 py-2 text-sm">
          링크 보내기
        </button>
      </form>

      {message && <p className="text-sm text-emerald-700">{message}</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
    </main>
  );
}
