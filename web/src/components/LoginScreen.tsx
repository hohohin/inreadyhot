"use client";

import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  Clock3,
  Eye,
  EyeOff,
  Flower2,
  Gem,
  LockKeyhole,
  PawPrint,
  UserRound,
} from "lucide-react";
import { login } from "@/lib/api";
import { errorText } from "@/lib/display";
import { Brand, ErrorBox } from "./ui";
import { RadarScope } from "./RadarScope";

export function LoginScreen() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      await login(username.trim(), password);
      const next = new URLSearchParams(location.search).get("next") || "/";
      const target = URL.canParse(next, location.origin) ? new URL(next, location.origin) : null;
      location.replace(
        target?.origin === location.origin &&
          ["/", "/admin", "/health", "/workspace"].includes(target.pathname)
          ? target.pathname + target.search
          : "/",
      );
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <div className="login-page">
      <header className="login-header">
        <Brand />
        <span className="team-label">团队工作台</span>
      </header>
      <main className="login-main">
        <section className="scope-panel">
          <div className="scope-top">
            <span className="scope-kicker">
              <i />
              监测范围
            </span>
            <span className="schedule">
              <Clock3 size={14} />
              08:00 / 20:00
            </span>
          </div>
          <h1>社媒热点监测</h1>
          <p>每半日追踪四平台消费品热点</p>
          <RadarScope />
          <div className="scope-footer">
            <span>
              <Gem />
              首饰
            </span>
            <span>
              <Flower2 />
              香薰
            </span>
            <span>
              <PawPrint />
              宠物用品（非食品）
            </span>
          </div>
        </section>
        <section className="login-form-panel">
          <div className="login-form-wrap">
            <div className="login-glyph">
              <LockKeyhole size={24} />
            </div>
            <h2>团队登录</h2>
            <p className="muted">使用团队账号进入热点看板</p>
            <form onSubmit={submit}>
              <label>
                账号
                <div className="input-icon">
                  <UserRound size={17} />
                  <input
                    autoComplete="username"
                    required
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="输入团队账号"
                  />
                </div>
              </label>
              <label>
                密码
                <div className="input-icon">
                  <LockKeyhole size={17} />
                  <input
                    autoComplete="current-password"
                    required
                    type={visible ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="输入密码"
                  />
                  <button
                    className="eye"
                    type="button"
                    aria-label={visible ? "隐藏密码" : "显示密码"}
                    onClick={() => setVisible(!visible)}
                  >
                    {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
              </label>
              {error && <ErrorBox message={error} />}
              <button className="primary login-submit" disabled={busy}>
                {busy ? "正在登录…" : "登录工作台"}
                <ArrowRight size={17} />
              </button>
            </form>
            {process.env.NODE_ENV === "development" && (
              <div className="presets">
                <span>开发账号快捷填充</span>
                <div>
                  {["admin", "ops1", "ops2"].map((name) => (
                    <button
                      key={name}
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setUsername(name);
                        setPassword(name === "admin" ? "admin123" : "ops123");
                        setError("");
                      }}
                    >
                      {name}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
