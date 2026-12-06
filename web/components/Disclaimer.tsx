import Link from "next/link";

export const DISCLAIMER_TEXT =
  "투자 권유가 아닙니다. 산 이유와 원문을 보여 드릴 뿐, 판단은 직접 하세요.";

export function Disclaimer() {
  return (
    <footer className="fixed inset-x-0 bottom-0 border-t border-zinc-200 bg-white/95 px-4 py-2 text-center text-xs text-zinc-500 backdrop-blur">
      {DISCLAIMER_TEXT}{" "}
      <Link href="/privacy" className="underline">
        개인정보 처리방침
      </Link>
    </footer>
  );
}
