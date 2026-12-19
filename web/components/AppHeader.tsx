"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useIsDemo } from "@/lib/demo";
import { getSupabase } from "@/lib/supabase";
import { useApi } from "@/lib/useApi";

const NAV = [
  { href: "/", label: "보유 종목" },
  { href: "/buy", label: "매수 기록하기" },
  { href: "/review", label: "복기" },
  { href: "/alerts", label: "알림" },
] as const;

export function AppHeader() {
  // A failed count just hides the badge; the link still works.
  const unread = useApi<{ count: number }>("/alerts/unread-count").data?.count ?? 0;
  const path = usePathname();
  const demo = useIsDemo();

  return (
    <header className="mb-5">
      {demo && (
        <p className="mb-3 border border-rule px-3 py-1.5 text-xs text-muted">
          데모 계정입니다 · 준비된 예시 데이터
        </p>
      )}
      <div className="flex items-baseline justify-between">
        <span className="text-2xl font-semibold tracking-tight">WHYs Invest</span>
        <button
          type="button"
          onClick={() => void getSupabase().auth.signOut()}
          className="text-sm text-muted underline underline-offset-2"
        >
          {demo ? "나가기" : "로그아웃"}
        </button>
      </div>
      <nav className="mt-3 flex gap-5 border-b border-rule text-sm">
        {NAV.map(({ href, label }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`-mb-px border-b-2 pb-2 ${
                active ? "border-ink font-semibold" : "border-transparent text-muted"
              }`}
            >
              {label}
              {href === "/alerts" && unread > 0 && (
                <span className="ml-1.5 rounded-sm bg-ink px-1.5 text-xs font-normal text-paper">
                  {unread}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
    </header>
  );
}
