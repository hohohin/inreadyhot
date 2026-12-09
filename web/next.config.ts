import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  devIndicators: false,
  agentRules: false,
  experimental: { agentUpgrade: false },
  images: { unoptimized: true },
  async rewrites() {
    const base = (process.env.NEXT_PUBLIC_API_BASE_URL || "").replace(/\/+$/, "");
    const target = process.env.API_PROXY_TARGET || base || "http://127.0.0.1:8000";
    if (!/^https?:\/\//i.test(target) || !URL.canParse(target)) return [];
    const destination = new URL(target);
    if (destination.search || destination.hash || destination.username || destination.password) return [];
    const publicRoot = base.replace(/\/api\/v1$/, "");
    const prefix = publicRoot.startsWith("/") && !publicRoot.startsWith("//") ? publicRoot : "";
    const paths = ["/api/:path*", "/media/:path*"];
    const sources = prefix ? ["", prefix] : [""];
    return sources.flatMap((source) =>
      paths.map((path) => ({
        source: source + path,
        destination: destination.href.replace(/\/+$/, "").replace(/\/api\/v1$/, "") + path,
      })),
    );
  },
};

export default config;
