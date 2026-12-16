import type { Metadata, Viewport } from "next";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import "./workspace.css";

export const metadata: Metadata = {
  title: process.env.NEXT_PUBLIC_M2_STAGING === "1" ? "M+2 · 測試版" : "M+2 · Tim Team",
  robots: { index: false, follow: false },
  appleWebApp: { capable: true, title: "M+2" },
};
export const viewport: Viewport = { viewportFit: "cover", themeColor: "#122c4b" };

const harbour = readFileSync(join(process.cwd(), "../tt_core/data_files/harbour.svg"), "base64");

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-HK">
      <body style={{ "--harbour": `url(data:image/svg+xml;base64,${harbour})` } as React.CSSProperties}>
        {children}
      </body>
    </html>
  );
}
