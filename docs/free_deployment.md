# 零成本公网部署与 Agent 运维手册（本地 PC / NAS + 免费内网穿透）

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

## 给接手部署的 AI Agent 的执行手册（Agent Runbook）

> [!IMPORTANT]
> 如果你是运行在部署机上的 AI Agent，请严格按以下步骤顺序执行，不要跳过检查或直接修改仓库代码来绕过环境配置问题。

### 1. 代码同步与环境基线
- 确认当前分支为 `dev` 并已拉取最新提交：
  ```powershell
  git status --short --branch
  git pull origin dev
  ```
- **Windows PowerShell 5.1 语法约定**：使用 `;` 与检查 `$LASTEXITCODE`（不要使用 `&&` 或 `||`）；本地 HTTP 验证请使用 `Invoke-RestMethod`（不要用 PowerShell 默认指向 `Invoke-WebRequest` 的 `curl` 别名）。
- **构建镜像参数**：[docker-compose.yml](../docker-compose.yml) 与前后端 `Dockerfile` 已内置 `PIP_INDEX_URL`（默认清华源）与 `NPM_REGISTRY`（默认淘宝源），无需修改 `Dockerfile` 或手动改源；若宿主机海外直连更快，仅需在 `.env` 中覆盖这两个变量即可。

### 2. 已有 `.env` 与 `pg_data` 卷的安全迁移规则（关键防坑）
在修改或重建 `.env` 之前，**必须先检查**宿主机是否已存在历史 Docker 卷：

```powershell
docker volume ls --filter name=pg_data
```

- **情况 A（保留旧数据）**：如果已存在 `*_pg_data` 卷且不能丢数据，**严禁删除 `.env` 并重新生成新的 `POSTGRES_PASSWORD`**（PostgreSQL 只在首次初始化空卷时设置 `radar` 用户密码，更换密码会导致后端报 `password authentication failed for user "radar"`）。应保留原有 `POSTGRES_PASSWORD`，对照 [.env.example](../.env.example) 补齐缺失的新变量（如 `APP_PORT`、`TS_HOSTNAME`、`TS_AUTHKEY`、`CLOUDFLARE_TUNNEL_TOKEN`、`PIP_INDEX_URL`、`NPM_REGISTRY`），并去掉 `CORS_ORIGINS` / `TEAM_USERS_JSON` 外层多余单引号。
- **情况 B（全新或演示库重建）**：如果之前部署未成功或无需保留旧数据，先执行清理命令移除旧卷，再让部署脚本重新初始化干净的 `.env`：
  ```powershell
  docker compose --profile quick-tunnel --profile tailscale-funnel --profile tailscale-private --profile cloudflare-tunnel down -v
  Remove-Item .env -ErrorAction SilentlyContinue
  ```

### 3. 标准启动与 5 步交付验收清单
1. **选择模式启动**：
   - 若用户要求立刻出链接或暂未提供 `TS_AUTHKEY` / `CLOUDFLARE_TUNNEL_TOKEN`，先执行：
     `.\scripts\deploy-free.ps1 -Mode quick-tunnel -Build`
   - 若用户已提供 `TS_AUTHKEY`（或已完成 Tailscale 后台配置），写入 `.env` 后执行：
     `.\scripts\deploy-free.ps1 -Mode tailscale-funnel -Build`（或 `tailscale-private` / `cloudflare-tunnel` / `local`）。
2. **核对容器状态**：运行 `docker compose ps`（如启用了隧道 profile 需加上 `--profile <模式>`），确认 `postgres` 与 `backend` 为 `healthy`，`web`、`caddy` 及所选隧道容器为 `Up`。
3. **核对健康接口**：读取 `.env` 中的 `APP_PORT`（默认 `80`），确认 `Invoke-RestMethod http://127.0.0.1:<APP_PORT>/health` 返回 `@{status=ok}`。
4. **核对登录接口**：
   - 若 `.env` 中 `TEAM_USERS_JSON` 为空，使用默认 `admin/admin123` 验证登录接口：
     ```powershell
     Invoke-RestMethod -Method Post -Uri http://127.0.0.1:<APP_PORT>/api/v1/auth/login -ContentType 'application/json' -Body '{"username":"admin","password":"admin123"}'
     ```
     确认响应中包含 `access_token` 与 `user`。
   - 若已配置 `TEAM_USERS_JSON`，使用其中一个已配置的用户名验证，不要用 `admin123` 误报失败。
5. **汇报交付结果**：向用户输出可点击的最终 HTTPS 访问地址、当前生效账号规则（默认测试账号 vs 已启用 `TEAM_USERS_JSON`），并提醒若要长期对外开放，应替换默认密码、填写真实 `DASHBOARD_PUBLIC_URL` 并开启 `SCHEDULER_ENABLED=true`。

### 4. 安全红线
- **禁止**在终端回显、日志摘要或回复中打印用户的 `TS_AUTHKEY`、`CLOUDFLARE_TUNNEL_TOKEN`、`POSTGRES_PASSWORD`、`JWT_SECRET`、`TIKHUB_API_KEY`、`OPENAI_API_KEY` 或自定义账号密码明文。
- **禁止**为了“先跑通”而在本地临时修改业务逻辑代码绕过配置或鉴权校验。

---

## 前置准备

1. 安装并启动 **Docker Desktop**（已内置 Docker Compose v2）。
2. 在仓库根目录使用一键脚本 [`scripts/deploy-free.ps1`](../scripts/deploy-free.ps1)（首次运行若无 `.env`，脚本会自动复制 [.env.example](../.env.example) 并生成随机 24 位 `POSTGRES_PASSWORD` 与 48 位 `JWT_SECRET`）。
3. 首次构建镜像或代码有更新时请加上 `-Build` 参数；后续仅切换模式或重启可省略 `-Build`。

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

适合团队长期使用的零成本方案：个人免费版 Tailscale 即可提供固定域名与自动 HTTPS 证书，无需信用卡、无需自备域名，配置文件见 [deploy/tailscale/funnel.json](../deploy/tailscale/funnel.json)。

1. 登录 Tailscale 控制台：[https://login.tailscale.com/admin](https://login.tailscale.com/admin)
   - 在 **DNS** 页面开启 **MagicDNS** 与 **HTTPS Certificates**。
   - 在 **Access Controls (ACL)** 中允许当前节点使用 Funnel（Tailscale 控制台首次开启时会提供一键引导）。
   - 在 **Settings -> Keys -> Generate auth key** 生成 Auth Key（建议勾选 **Reusable**、取消勾选 **Ephemeral**，避免容器重建后节点身份漂移）。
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

如果你不希望看板暴露给公网陌生人，仅允许团队成员手机/电脑登录同一个 Tailnet 后访问，请使用 `tailscale-private`（对应 [deploy/tailscale/private.json](../deploy/tailscale/private.json)，`AllowFunnel` 为 `false`）：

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

## 从演示数据切换到真实半日采集

演示验收通过后，如需让工作台每日 `08:00` 与 `20:00` 自动抓取真实四平台数据并走多模态 AI 分析：

1. 编辑 `.env`：
   - 填写 `TIKHUB_API_KEY`（如 TikTok 改走 Apify 备援，设置 `TIKTOK_PROVIDER=apify` 并填写 `APIFY_API_TOKEN`）。
   - 填写 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`AI_FAST_MODEL`、`AI_STRONG_MODEL`（需支持图片输入的视觉模型）。
   - 开启半日定时调度并关闭演示数据自动注入：
     ```dotenv
     AUTO_SEED_DEMO=false
     PIPELINE_MOCK_MODE=false
     SCHEDULER_ENABLED=true
     DASHBOARD_PUBLIC_URL=https://你的固定访问地址
     ```
2. 重启后端容器使配置生效：
   ```powershell
   docker compose up -d backend
   ```
3. 使用管理员账号登录看板右上角 `/admin`（管理后台），为 `jewelry`、`aroma`、`pet_non_food` 配置或核对种子关键词、种子博主池与各平台过滤门槛，随后可点击右上角「立即触发采集」或等待下一个 `08:00 / 20:00` 调度窗口。

---

## Windows / NAS 常驻运行检查清单

公网或团队长期运行前，建议逐项确认：

1. **开启半日定时调度**：确认 `.env` 设置 `SCHEDULER_ENABLED=true`。
2. **对齐战报深链地址**：确认 `.env` 中的 `DASHBOARD_PUBLIC_URL` 与实际对外 HTTPS 地址一致，保证战报与卡片跳转链接准确。
3. **替换默认测试账号**：对公网开放前（`quick-tunnel`、`tailscale-funnel`、`cloudflare-tunnel`），务必在 `.env` 中配置 `TEAM_USERS_JSON` 替换默认的 `admin123` / `ops123` 密码。
4. **确认密钥已随机化**：确认 `.env` 中的 `POSTGRES_PASSWORD` 与 `JWT_SECRET` 不是 [.env.example](../.env.example) 的占位默认值（使用 `deploy-free.ps1` 自动初始化时已完成替换）。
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

若需恢复默认测试账号，将 `TEAM_USERS_JSON=` 留空并执行 `docker compose up -d backend` 即可。

### 2. 后端日志出现 `password authentication failed for user "radar"`？

通常是因为先前已初始化过 `pg_data` 卷，后来重建了 `.env` 导致 `POSTGRES_PASSWORD` 与数据库卷里的旧密码不一致：
- **要保留数据**：把 `.env` 中的 `POSTGRES_PASSWORD` 改回当初初始化 `pg_data` 时使用的密码，再执行 `docker compose up -d backend`。
- **无需保留旧数据**：执行 `docker compose down -v` 清空旧数据库卷后，再重新启动即可。

### 3. 访问首页或登录接口报 `502 Bad Gateway`？

说明 `caddy` 已启动但 `backend` 或 `web` 尚未就绪或启动崩溃。先检查容器健康状态与后端日志：

```powershell
docker compose ps
docker compose logs --tail 50 backend
```

### 4. Docker 构建时 `pip` 或 `pnpm` 网络超时？

`docker-compose.yml` 默认注入清华 PyPI 源（`PIP_INDEX_URL`）与淘宝 npm 镜像（`NPM_REGISTRY`）。如果当前机器处于代理环境或特定镜像站异常，可在 `.env` 中切换源（例如改回官方源 `https://pypi.org/simple` 与 `https://registry.npmjs.org`）后带 `-Build` 重建：

```powershell
.\scripts\deploy-free.ps1 -Mode quick-tunnel -Build
```

### 5. 宿主机 80 端口被占用（如 IIS、Nginx 或系统服务冲突）怎么办？

在 `.env` 中修改 `APP_PORT` 为其他空闲端口（例如 `8080`）：

```dotenv
APP_PORT=8080
```

然后重新运行 `.\scripts\deploy-free.ps1 -Mode <你的模式>`。宿主机本地入口会变为 `http://localhost:8080`，**不影响内网隧道**（Tunnel 容器依然走 Docker 内网 `http://caddy:80`）。

### 6. 查看各隧道日志定位公网入口问题

```powershell
# 查看 Quick Tunnel 日志（排查临时公网 URL）
docker compose --profile quick-tunnel logs --tail 80 quick-tunnel

# 查看 Tailscale Funnel / Private 日志（排查 TS_AUTHKEY 或 ACL 权限）
docker compose --profile tailscale-funnel logs --tail 40 tailscale-funnel
docker compose --profile tailscale-private logs --tail 40 tailscale-private

# 查看 Cloudflare Named Tunnel 日志
docker compose --profile cloudflare-tunnel logs --tail 40 cloudflare-tunnel
```
