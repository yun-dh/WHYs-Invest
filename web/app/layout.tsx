import type { Metadata, Viewport } from "next";
import { IBM_Plex_Sans_KR, Noto_Serif_KR } from "next/font/google";
import { Disclaimer } from "@/components/Disclaimer";
import { ServiceWorkerRegister } from "@/components/ServiceWorkerRegister";
import "./globals.css";

const plex = IBM_Plex_Sans_KR({ weight: ["400", "600"], variable: "--font-plex", display: "swap" });
const notoSerif = Noto_Serif_KR({ weight: ["400", "600"], variable: "--font-noto-serif", display: "swap" });

export const metadata: Metadata = {
  title: "WHYs Invest",
  description: "산 이유를 기록하고, 이유가 흔들릴 때 알려 주는 투자 사후관리",
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#f3f5f7",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`h-full antialiased ${plex.variable} ${notoSerif.variable}`}>
      <body className="flex min-h-full flex-col pb-12">
        <ServiceWorkerRegister />
        {children}
        <Disclaimer />
      </body>
    </html>
  );
}
