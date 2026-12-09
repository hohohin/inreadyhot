"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { Activity, Compass, FolderKanban, LogOut, SlidersHorizontal } from "lucide-react";
import { clearSession, getMe, loginPath, tokenKey } from "@/lib/api";
import { useResource } from "@/lib/use-resource";
import { Brand, ErrorBox, Loading } from "./ui";

const pages = [
  { href: "/", name: "热点双榜", icon: Compass },
  { href: "/workspace", name: "协作池", icon: FolderKanban },
  { href: "/admin", name: "管理台", icon: SlidersHorizontal },
  { href: "/health", name: "批次监控", icon: Activity },
];

async function verify() {
  if (localStorage.getItem(tokenKey)) return getMe();
  window.location.replace(loginPath());
  return null;
}

export function TeamShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { data: user, error, reload } = useResource(verify);
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (!event.key || event.key === tokenKey) reload();
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [reload]);
  if (!user)
    return (
      <main className="guard">
        <Brand />
        {error ? <ErrorBox message={error} retry={reload} /> : <Loading label="正在验证团队身份…" />}
      </main>
    );
  return (
    <>
      <header className="topbar">
        <div className="top-inner">
          <Link href="/" aria-label="半日热点雷达首页">
            <Brand />
          </Link>
          <nav aria-label="主导航">
            {pages.map(({ href, name, icon: Icon }) => (
              <Link
                key={href}
                href={href}
                className={path === href ? "active" : ""}
                aria-current={path === href ? "page" : undefined}
              >
                <Icon size={17} />
                {name}
              </Link>
            ))}
          </nav>
          <div className="account">
            <span className="avatar">{(user.display_name || user.username).slice(0, 1).toUpperCase()}</span>
            <span>{user.display_name || user.username}</span>
            <button
              type="button"
              className="icon-button"
              title="退出登录"
              aria-label="退出登录"
              onClick={() => {
                clearSession();
                window.location.replace("/login");
              }}
            >
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </header>
      <main className="main">{children}</main>
    </>
  );
}
