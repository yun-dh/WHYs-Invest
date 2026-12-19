"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { startDemo } from "@/lib/demo";
import { getSupabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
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

  async function enterDemo() {
    setError(null);
    try {
      await startDemo();
      router.replace("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "데모를 시작하지 못했어요.");
    }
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
        <h1 className="text-3xl font-semibold tracking-tight">WHYs Invest</h1>
        <p className="mt-1 text-sm text-muted">
          산 이유를 적어 두고, 그 이유가 흔들릴 때를 챙겨 보세요.
        </p>
      </div>

      <button
        type="button"
        onClick={signInWithGoogle}
        className="rounded-sm bg-ink px-4 py-3 text-sm font-medium text-paper"
      >
        Google로 계속하기
      </button>

      <button
        type="button"
        onClick={enterDemo}
        className="rounded-sm border border-muted/50 px-4 py-3 text-sm"
      >
        데모로 둘러보기
      </button>

      <form onSubmit={sendMagicLink} className="flex flex-col gap-2">
        <label htmlFor="email" className="text-sm text-muted">
          또는 이메일로 로그인 링크 받기
        </label>
        <input
          id="email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="rounded-sm border border-muted/50 px-3 py-2 text-sm"
          placeholder="you@example.com"
        />
        <button type="submit" className="rounded-sm border border-muted/50 px-4 py-2 text-sm">
          링크 보내기
        </button>
      </form>

      {message && <p className="text-sm text-ink font-semibold">{message}</p>}
      {error && <p className="text-sm text-up">{error}</p>}
    </main>
  );
}
