import type { Metadata, Viewport } from "next";
import { Disclaimer } from "@/components/Disclaimer";
import "./globals.css";

export const metadata: Metadata = {
  title: "Why:Point",
  description: "산 이유를 기록하고, 이유가 흔들릴 때 알려 주는 투자 사후관리",
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#111827",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className="h-full antialiased">
      <body className="flex min-h-full flex-col pb-12">
        {children}
        <Disclaimer />
      </body>
    </html>
  );
}
