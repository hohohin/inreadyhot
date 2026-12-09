import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "半日热点雷达 · 团队工作台", template: "%s · 半日热点雷达" },
  description: "首饰、香薰与宠物非食品的半日热点监测与团队选题协作。",
  icons: { icon: "/radar.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
