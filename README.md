# 运营帮帮 · 半日热点雷达

供选品与内容运营团队每 12 小时查看**抖音、小红书（视频 + 图文多图）、微信视频号、TikTok** 的起量内容。看板覆盖**首饰、香薰、宠物用品（严格非食品）**，支持飙升榜、黑马榜、历史半日快照、团队状态标注、导出表格、博主池审核以及 AI 爆款拆解。

> [!TIP]
> 如果你在另一台电脑通过 **AI Agent** 接手部署或排查运维问题，请优先阅读并执行 [**免费部署与 Agent 运维手册**](docs/free_deployment.md)。

## 当前交付状态

- **阶段 1–3 已完整集成**：PostgreSQL 16 + Alembic 迁移、四平台适配器与防盗链本地图片归档、双榜评分与冷启动平滑、两阶段多模态 AI 漏斗、APScheduler 半日调度（08:00 / 20:00）、FastAPI `/api/v1`、Next.js 看板、Docker Compose + Caddy 及 4 种零成本内网穿透方案。
- **阶段 4 已预留接口**：Hermes Agent 战报推送钩子（`GET /api/v1/digest/latest`、批次完成回调 `on_batch_complete`、CLI/HMAC Webhook 双模式）已内置，默认关闭（`HERMES_ENABLED=false`），待阶段 1–3 线上稳定运行后开启。

## 仓库目录结构

- `backend/app/db/`：SQLAlchemy 异步模型（7 张业务表）、会话管理与幂等演示种子数据；`backend/alembic/` 管理迁移历史。
- `backend/app/schemas/` & `backend/app/api/`：冻结的 REST 契约与 `/api/v1` 路由（鉴权、批次、内容与标注、博主池、垂类配置、战报）。
- `backend/app/adapters/`、`backend/app/engine/`、`backend/app/services/`：四平台采集适配、媒体本地归档、双榜评分引擎、多模态 AI 漏斗、半日流水线编排与 Hermes 钩子。
- `backend/tests/`：数据库模型、评分引擎、适配器、AI 流水线、配置解析与全链路集成测试（130 个用例）。
- `web/`：Next.js（App Router standalone）+ Tailwind CSS 团队看板（`/login`、`/`、` /workspace`、`/admin`、`/health`）。
- `deploy/tailscale/`：Tailscale Funnel（公网 HTTPS）与 Tailscale Private（团队内网 HTTPS）反代配置。
- `scripts/deploy-free.ps1`：Windows PowerShell 5.1 兼容的一键初始化、部署与健康验收脚本。
- `docker-compose.yml` & `Caddyfile` & `.env.example`：全栈容器编排与环境变量模板。
- [docs/technical_design.md](docs/technical_design.md) & [docs/free_deployment.md](docs/free_deployment.md)：系统技术设计与零成本部署/Agent 运维手册。

---

## 快速部署（Docker Compose 与零成本公网访问）

### 方式 A：一键部署脚本（推荐，Windows PowerShell 5.1+）

无需云服务器或信用卡，使用宿主机 Docker Desktop + 免费内网穿透即可向团队提供 HTTPS 访问：

```powershell
# 1. 1 分钟免账号临时公网地址（生成 https://*.trycloudflare.com）
.\scripts\deploy-free.ps1 -Mode quick-tunnel -Build

# 2. 3 分钟永久固定公网 HTTPS（免信用卡/免域名，需先在 .env 填入 TS_AUTHKEY）
.\scripts\deploy-free.ps1 -Mode tailscale-funnel -Build

# 3. 仅同 Tailnet 团队设备可见的私有 HTTPS
.\scripts\deploy-free.ps1 -Mode tailscale-private -Build

# 4. 使用自有域名（Cloudflare Named Tunnel，需先填入 CLOUDFLARE_TUNNEL_TOKEN）
.\scripts\deploy-free.ps1 -Mode cloudflare-tunnel -Build

# 5. 仅本机/局域网启动（无隧道）
.\scripts\deploy-free.ps1 -Mode local -Build

# 停止全部服务与隧道容器（保留 pg_data 与 media_storage 卷）
.\scripts\deploy-free.ps1 -Down
```

脚本会自动初始化 `.env` 并生成随机 `POSTGRES_PASSWORD` 与 `JWT_SECRET`、启动全栈容器、轮询 `/health`，并输出最终可访问的 HTTPS 地址与有效账号提示。详见 [免费部署与 Agent 运维手册](docs/free_deployment.md)。

### 方式 B：标准 Docker Compose 命令（仅本机 `http://localhost`）

```powershell
Copy-Item .env.example .env
# 编辑 .env：至少替换 POSTGRES_PASSWORD 与 JWT_SECRET
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost/health
```

宿主机仅由 Caddy 暴露端口（默认 `APP_PORT=80`）；PostgreSQL 就绪后，后端容器会在启动时自动执行 `alembic upgrade head` 并初始化默认垂类（及演示数据）。

---

## 默认账号与鉴权

未设置 `TEAM_USERS_JSON` 时，系统自动启用以下内置测试账号：

| 用户名 | 密码 | 显示名 | 角色 |
| --- | --- | --- | --- |
| `admin` | `admin123` | 管理员 | `admin` |
| `ops1` | `ops123` | 选品运营A | `member` |
| `ops2` | `ops123` | 内容运营B | `member` |

- `POST /api/v1/auth/login` 返回 HS256 Bearer token。榜单、战报、标注、博主管理、垂类配置与 `POST /api/v1/batches/trigger` 手动触发半日流水线均已全链路打通。
- **重要约定**：一旦 `.env` 中 `TEAM_USERS_JSON` 设为非空 JSON 数组，**所有内置默认账号立即停用**，系统仅允许 `TEAM_USERS_JSON` 中的账号登录。后端已兼容 Docker Compose `env_file` 传入的引号包裹格式。

---

## 运行模式切换（演示 / Mock 联调 / 真实半日采集）

通过调整根目录 `.env` 中的以下关键开关即可切换运行模式（修改后执行 `docker compose up -d backend` 生效）：

| 变量 | 纯演示模式（默认） | 流水线 Mock 联调 | 真实半日采集（生产） |
| --- | --- | --- | --- |
| `AUTO_SEED_DEMO` | `true` | `false`（或清空重来） | `false` |
| `PIPELINE_MOCK_MODE` | `false` | `true` | `false` |
| `SCHEDULER_ENABLED` | `false` | `true` / 按需手动触发 | `true`（每日 08:00 / 20:00） |
| `TIKHUB_API_KEY` | 留空 | 留空 | 必填（TikTok 选 `apify` 时同时填 `APIFY_API_TOKEN`） |
| `OPENAI_API_KEY` / 模型 | 留空 | 留空 | 必填（兼容 OpenAI 协议接口 + `AI_FAST_MODEL` / `AI_STRONG_MODEL`） |
| `DASHBOARD_PUBLIC_URL` | `http://localhost:3000` 或 `http://localhost` | 实际地址 | 对外固定 HTTPS 地址（如 `https://inreadyhot.<tailnet>.ts.net`） |
| `TEAM_USERS_JSON` | 可留空使用默认账号 | 可留空 | 建议替换为团队真实账号与强密码 |

---

## 本地开发与自测

### 后端（Python 3.12+）

在仓库根目录执行（首次默认使用本地 SQLite `trend_radar.db`）：

```powershell
Copy-Item .env.example .env
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "./backend[dev]"
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --reload
```

- 接口文档：`http://localhost:8000/docs`；健康检查：`http://localhost:8000/health`。
- 使用本地 PostgreSQL 时，将 `.env` 中 `DATABASE_URL` 设为 `postgresql+asyncpg://radar:password@localhost:5432/trend_radar`。
- 运行测试与静态检查：
  ```powershell
  python -m pytest backend/tests
  python -m ruff check backend
  ```

### 前端（Next.js，Node 20+ / pnpm）

```powershell
Set-Location web
pnpm install --frozen-lockfile
pnpm dev
```

独立运行本地前端开发服务器时，请在 `.env` 中确认 `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1`（同源 Docker Compose 下保持 `/api/v1`）。上线或提交前在 `web/` 目录运行：

```powershell
pnpm exec tsc --noEmit
pnpm lint
pnpm build
```

---

## 查询约定

- 榜单默认选择按调度时间排序的最新批次；指定 `batch_id` 时优先使用该期快照，尚无快照的内容回退主表指标；空批次返回空榜。
- `platforms` 支持重复传参或逗号分隔。单平台按流速排序，多平台按归一化分数排序，黑马榜按黑马倍数排序。
- 传入 `team_status` 即进入工作台视角，默认跨批次保留已跟进条目；显式指定 `board_type` 时同时应用该榜热度门槛。
- 战报取最近一个 `success` 或 `partial_failed` 批次，每个启用垂类最多返回 3 条。

---

## 环境变量参考

后端从仓库根目录 `.env` 读取配置，进程环境变量优先级更高。完整模板见 [.env.example](.env.example)。

| 分类 | 变量名 | 说明 |
| --- | --- | --- |
| 数据库与演示 | `DATABASE_URL`、`POSTGRES_PASSWORD`、`AUTO_SEED_DEMO`、`MEDIA_STORAGE_DIR` | 本地默认 SQLite；Compose 自动拼接 `postgresql+asyncpg://radar:${POSTGRES_PASSWORD}@postgres:5432/trend_radar` 并挂载 `/srv/media`。 |
| 团队鉴权与前端 | `JWT_SECRET`、`JWT_EXPIRE_HOURS`、`TEAM_USERS_JSON`、`DASHBOARD_PUBLIC_URL`、`CORS_ORIGINS`、`NEXT_PUBLIC_API_BASE_URL` | `TEAM_USERS_JSON` 支持覆盖默认账号（格式为 `[{"username":"...","password":"...","display_name":"...","role":"admin\|member"}]`）；`CORS_ORIGINS` 支持 JSON 数组或逗号分隔；同源 Compose 保持 `NEXT_PUBLIC_API_BASE_URL=/api/v1`。 |
| 构建加速镜像 | `PIP_INDEX_URL`、`NPM_REGISTRY` | Docker 构建加速源，默认使用清华 PyPI 源（`https://pypi.tuna.tsinghua.edu.cn/simple`）与淘宝 npm 镜像（`https://registry.npmmirror.com`），构建直连超时时可自动生效或按需改回官方源。 |
| 调度与采集 | `SCHEDULER_ENABLED`、`SCHEDULER_TIMEZONE`、`PIPELINE_MOCK_MODE`、`TIKHUB_API_KEY`、`TIKHUB_BASE_URL`、`MAX_SEARCH_PAGES_PER_KEYWORD`、`DAILY_TIKHUB_CALL_CAP`、`TIKTOK_PROVIDER`、`APIFY_API_TOKEN` | `SCHEDULER_TIMEZONE` 默认 `Asia/Shanghai`；`TIKTOK_PROVIDER` 支持 `tikhub`（默认）或 `apify` 备援。 |
| 多模态 AI | `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`AI_FAST_MODEL`、`AI_STRONG_MODEL`、`MAX_AI_ITEMS_PER_BATCH`、`ASR_ENABLED` | Stage 1 快速初筛与 Stage 2 深度拆解共用兼容 OpenAI 的接口地址与密钥，`MAX_AI_ITEMS_PER_BATCH` 控制单批 AI 漏斗上限（默认 60），`ASR_ENABLED` 控制抖音/TikTok 高分条目的语音转写。 |
| Hermes 预留 | `HERMES_ENABLED`、`HERMES_MODE`、`HERMES_TARGET_CHANNEL`、`HERMES_WEBHOOK_URL`、`HERMES_WEBHOOK_SECRET` | 阶段 4 战报推送开关，支持 `cli` 与签名 `webhook` 两种模式，默认关闭。 |
| 宿主机端口与隧道 | `APP_PORT`、`TS_HOSTNAME`、`TS_AUTHKEY`、`CLOUDFLARE_TUNNEL_TOKEN` | `APP_PORT` 默认 `80`；其余变量仅在启用对应 Docker Compose 穿透 profile 时读取。 |
