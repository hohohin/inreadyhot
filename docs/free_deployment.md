# 零成本公网部署指南（本地 PC / NAS + 免费内网穿透）

无需购买云服务器、无需信用卡、也无需先注册域名，即可用团队的一台 Windows 电脑或家用/办公室 NAS，将「运营帮帮 · 半日热点雷达」稳定提供给团队公网或内网访问。

## 为什么选择「本地电脑 / NAS + 免费隧道」而不是免费云 PaaS？

| 对比项 | 免费云 PaaS（Render / Railway / Fly 等） | 本地 PC / NAS + 免费内网穿透 |
| --- | --- | --- |
| 休眠与冷启动 | 免费实例常在闲置 15 分钟后休眠，定时采集容易漏跑 | 机器常开即 24 小时在线，12 小时半日调度稳定执行 |
| 数据库与图片存储 | 免费版通常无持久化磁盘或额度极小，重启可能丢失封面图与快照 | 使用本地 Docker 命名卷（`pg_data`、`media_storage`），数据完全自主掌控 |
| 资源上限与费用 | 内存受限（常见 512MB），Postgres + Next.js + FastAPI 易 OOM | 充分使用本机内存与硬盘，零月租成本 |
| HTTPS 与公网入口 | 受限于平台域名与配额，多数仍需绑定信用卡 | Cloudflare / Tailscale 免费提供自动 HTTPS 加密隧道，0 信用卡可用 |

> [!TIP]
> 架构说明：宿主机仅由 Caddy（默认端口 `APP_PORT=80`）统一承接流量，所有隧道容器均在 Docker 内网将请求转发到 `http://caddy:80`，数据库与后端端口不直接暴露到公网。

---

## 前置准备

1. 安装并启动 **Docker Desktop**（已内置 Docker Compose v2）。
2. 在仓库根目录使用一键脚本 `.\scripts\deploy-free.ps1`（首次运行若无 `.env`，脚本会自动复制 `.env.example` 并生成随机 24 位 `POSTGRES_PASSWORD` 与 48 位 `JWT_SECRET`）。
3. 首次构建镜像请加上 `-Build` 参数；后续仅切换模式或重启可省略 `-Build`。

---

## 方案对比与一键启动

| 模式（`--profile` / `-Mode`） | 公网 / 内网范围 | 域名稳定性 | 所需前置条件 |
| --- | --- | --- | --- |
| `quick-tunnel` | 公网可访问 | 临时随机 `*.trycloudflare.com`，重启会变 | **零配置**（无需账号、无需域名） |
| `tailscale-funnel` | 公网可访问 | **永久固定** `https://<节点>.<tailnet>.ts.net` | 免费 Tailscale 账号（0 信用卡、0 域名） |
| `tailscale-private` | 仅同 Tailnet 成员可访问 | **永久固定** `https://<节点>.<tailnet>.ts.net` | 免费 Tailscale 账号，最高安全性 |
| `cloudflare-tunnel` | 公网可访问 | **永久自定义域名** `https://radar.你的域名` | 已有托管在 Cloudflare 的域名 |
| `local` | 仅本机 / 局域网 | `http://localhost` | 无需外部账号 |

### 1. 1 分钟极速体验：Quick Tunnel（`quick-tunnel`）

适合临时演示、功能验收或快速给团队看一眼看板：无需注册任何账号或购买域名。

```powershell
.\scripts\deploy-free.ps1 -Mode quick-tunnel -Build
```

脚本会在容器就绪并完成 `/health` 检查后，自动从 `quick-tunnel` 日志提取 `https://xxxx.trycloudflare.com` 地址并打印到终端。

> [!NOTE]
> Quick Tunnel 的域名在重启隧道容器后会重新分配，且不适合作为长期固定入口。长期使用推荐下方的 **Tailscale Funnel**。

---

### 2. 3 分钟永久公网 HTTPS：Tailscale Funnel（`tailscale-funnel`，0 信用卡、0 域名）

适合团队长期使用的零成本方案：个人免费版 Tailscale 即可提供固定域名与自动 HTTPS 证书，无需信用卡、无需自备域名，配置文件见 `deploy/tailscale/funnel.json`。

1. 登录 Tailscale 控制台：[https://login.tailscale.com/admin](https://login.tailscale.com/admin)
   - 在 **DNS** 页面开启 **MagicDNS** 与 **HTTPS Certificates**。
   - 在 **Access Controls (ACL)** 中允许当前节点使用 Funnel（Tailscale 控制台首次开启时会提供一键引导）。
   - 在 **Settings -> Keys -> Generate auth key** 生成 Auth Key（建议勾选 **Reusable**，避免每次重建容器都重新生成）。
2. 编辑根目录 `.env`：
   ```dotenv
   TS_HOSTNAME=inreadyhot
   TS_AUTHKEY=tskey-auth-xxxxxxxxxxxx
   ```
3. 启动服务：
   ```powershell
   .\scripts\deploy-free.ps1 -Mode tailscale-funnel -Build
   ```
脚本会自动通过 `tailscale status --json` 提取并打印永久地址（例如 `https://inreadyhot.<your-tailnet>.ts.net`）。

---

### 3. 团队私有加密访问：Tailscale Private（`tailscale-private`）

如果你不希望看板暴露给公网陌生人，仅允许团队成员手机/电脑登录同一个 Tailnet 后访问，请使用 `tailscale-private`（对应 `deploy/tailscale/private.json`，`AllowFunnel` 为 `false`）：

1. 同上在 `.env` 配置 `TS_HOSTNAME` 与 `TS_AUTHKEY`。
2. 运行：
   ```powershell
   .\scripts\deploy-free.ps1 -Mode tailscale-private -Build
   ```
3. 只有登录同一个 Tailscale 网络的团队设备才能打开 `https://<TS_HOSTNAME>.<your-tailnet>.ts.net`。

---

### 4. 自有域名接入：Cloudflare Named Tunnel（`cloudflare-tunnel`）

如果你已有域名且 DNS 托管在 Cloudflare，可绑定自己的固定域名：

1. 登录 Cloudflare Zero Trust 控制台 -> **Networks -> Tunnels -> Create a tunnel**（选择 **Cloudflared**）。
2. 复制 Tunnel Token，填入 `.env`：
   ```dotenv
   CLOUDFLARE_TUNNEL_TOKEN=eyJhIjoi...
   ```
3. 在该 Tunnel 的 **Public Hostname** 中添加域名，将 **Service** 指向 `http://caddy:80`。
4. 启动服务：
   ```powershell
   .\scripts\deploy-free.ps1 -Mode cloudflare-tunnel -Build
   ```

---

## 停止服务

一键安全停止所有主服务与 4 种隧道容器（不会删除数据库 `pg_data` 和媒体 `media_storage` 命名卷）：

```powershell
.\scripts\deploy-free.ps1 -Down
```

---

## Windows / NAS 常驻运行检查清单

公网或团队长期运行前，建议逐项确认：

1. **开启半日定时调度**：在 `.env` 设置 `SCHEDULER_ENABLED=true`，随后重启 `backend`（`docker compose up -d backend`），确保每 12 小时自动抓取与评分。
2. **对齐战报深链地址**：将 `.env` 中的 `DASHBOARD_PUBLIC_URL` 改为实际对外的 HTTPS 地址（例如 `https://inreadyhot.<tailnet>.ts.net` 或你的自定义域名），保证战报消息中的跳转链接准确。
3. **替换默认测试账号**：对公网开放前（`quick-tunnel`、`tailscale-funnel`、`cloudflare-tunnel`），务必在 `.env` 中配置 `TEAM_USERS_JSON` 替换掉默认的 `admin123` / `ops123` 密码。
4. **确认密钥已随机化**：确认 `.env` 中的 `POSTGRES_PASSWORD` 与 `JWT_SECRET` 不是 `.env.example` 的占位默认值（使用 `deploy-free.ps1` 自动初始化时已完成替换）。
5. **宿主机防休眠与自启动**：
   - Windows：在「电源和睡眠」设置中关闭自动睡眠与休眠；在 Docker Desktop 设置中开启 **Start Docker Desktop when you sign in to your computer**。
   - 容器重启策略：`docker-compose.yml` 已为 `postgres`、`backend`、`web`、`caddy` 及全部隧道服务配置 `restart: unless-stopped`。

---

## 常见问题排查

### 1. 配置了 `TEAM_USERS_JSON` 后，默认账号 `admin` / `ops1` 无法登录？

**这是预期行为。** 只要 `.env` 中 `TEAM_USERS_JSON` 非空，系统就会完全以其中的自定义账号列表为准，**自动停用**默认演示账号（`admin/admin123`、`ops1/ops123`、`ops2/ops123`）。

请确保 `TEAM_USERS_JSON` 为合法 JSON 数组（不要遗漏 `display_name` 和 `role` 字段，且用户名不可重复）：

```dotenv
TEAM_USERS_JSON=[{"username":"lead","password":"强密码1","display_name":"选品负责人","role":"admin"},{"username":"buyer","password":"强密码2","display_name":"选品运营","role":"member"}]
```

若需恢复默认测试账号，将 `TEAM_USERS_JSON=` 留空并重启 `backend` 即可。

### 2. 宿主机 80 端口被占用（如 IIS、Nginx 或系统服务冲突）怎么办？

在 `.env` 中修改 `APP_PORT` 为其他空闲端口（例如 `8080`）：

```dotenv
APP_PORT=8080
```

然后重新运行 `.\scripts\deploy-free.ps1 -Mode <你的模式>`。宿主机端口会变为 `http://localhost:8080`，**不影响内网隧道**（Tunnel 容器依然走 Docker 内网 `http://caddy:80`）。

### 3. 后端或隧道启动异常，如何查看日志？

```powershell
# 查看后端最近 40 行日志（数据库迁移、环境变量校验、API 启动报错）
docker compose logs --tail 40 backend

# 查看 Quick Tunnel 日志（排查临时公网 URL）
docker compose --profile quick-tunnel logs --tail 80 quick-tunnel

# 查看 Tailscale Funnel / Private 日志（排查 TS_AUTHKEY 或 ACL 权限）
docker compose --profile tailscale-funnel logs --tail 40 tailscale-funnel
docker compose --profile tailscale-private logs --tail 40 tailscale-private

# 查看 Cloudflare Named Tunnel 日志
docker compose --profile cloudflare-tunnel logs --tail 40 cloudflare-tunnel
```
