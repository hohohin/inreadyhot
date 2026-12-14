# 运营帮帮 · 半日热点雷达

供选品与内容运营团队每 12 小时查看抖音、小红书、微信视频号和 TikTok 的起量内容。看板覆盖首饰、香薰与非食品宠物用品，支持飙升榜、黑马榜、历史快照、团队标注和候选博主入池。

## 架构

Caddy 将看板请求转发到 Next.js，将 API 请求转发到 FastAPI，并从共享卷提供封面与配图。后端使用 SQLAlchemy 异步访问 PostgreSQL 16。Alembic 管理七张业务表，本地开发也支持 SQLite。本轨道提供数据底座、冻结 API 与本地演示。采集、AI 流水线和前端由各自轨道集成。系统设计见 [技术方案](docs/technical_design.md)。

## 本地启动

使用 Python 3.12，在仓库根目录运行以下 PowerShell 命令。首次开发可使用默认 SQLite。已有虚拟环境时直接使用其中的 Python。

```powershell
Copy-Item .env.example .env
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "./backend[dev]"
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --reload
```

健康检查位于 `http://localhost:8000/health`，交互式接口文档位于 `http://localhost:8000/docs`。使用 PostgreSQL 时，先创建数据库，在根目录 `.env` 设置 `DATABASE_URL=postgresql+asyncpg://radar:password@localhost:5432/trend_radar`，再执行同样的迁移与启动命令。Alembic 支持 `-x database_url=<异步连接串>` 临时指定目标，加 `--sql` 可离线输出迁移 SQL。

首次启动会补齐三个默认垂类并保留已有配置。当内容和批次两张表均为空且 `AUTO_SEED_DEMO=true` 时，后端生成三个连续半日的演示快照和本地 SVG 配图。演示原帖 URL 为示例地址。`AUTO_SEED_DEMO=false` 可启动仅含默认垂类的业务库。

## Docker Compose

集成含 `web/Dockerfile` 的前端轨道后，在仓库根目录准备 `.env`。将 `POSTGRES_PASSWORD` 设为随机 URL 安全字符串，替换 `JWT_SECRET` 和团队账号，将 `DASHBOARD_PUBLIC_URL` 设为实际看板地址（本机 Compose 为 `http://localhost`），然后启动整套服务。

```powershell
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost/health
```

浏览器访问 `http://localhost`。PostgreSQL 就绪后，后端会先升级数据库再提供 API。数据库与媒体使用独立命名卷。单独调试本轨道可运行 `docker compose up --build -d backend`，随后用 `docker compose exec backend python -c "import httpx; print(httpx.get('http://localhost:8000/health').json())"` 检查服务。只有 Caddy 向宿主机发布端口。

### 零成本公网部署（一键脚本）

无需云服务器或域名，可通过内网穿透把本地 PC / NAS 暴露为 HTTPS 看板。详见 [免费部署指南](docs/free_deployment.md)，或直接使用一键脚本 [`.\scripts\deploy-free.ps1`](scripts/deploy-free.ps1)：

```powershell
# 1 分钟免账号临时公网地址（quick-tunnel）
.\scripts\deploy-free.ps1 -Mode quick-tunnel -Build

# 3 分钟永久公网 HTTPS（tailscale-funnel，需先配置 TS_AUTHKEY）
.\scripts\deploy-free.ps1 -Mode tailscale-funnel -Build

# 停止全部服务与隧道
.\scripts\deploy-free.ps1 -Down
```

可选模式：`quick-tunnel`、`tailscale-funnel`、`tailscale-private`、`cloudflare-tunnel`、`local`。

## 本地测试账号

| 用户名 | 密码 | 显示名 | 角色 |
| --- | --- | --- | --- |
| admin | admin123 | 管理员 | admin |
| ops1 | ops123 | 选品运营A | member |
| ops2 | ops123 | 内容运营B | member |

`POST /api/v1/auth/login` 返回 Bearer token。读取榜单和战报可直接发 GET 请求。标注、博主管理、垂类修改和手动触发批次需携带 `Authorization: Bearer <token>`。手动触发会创建 `running` 批次，采集轨道在后续阶段接管执行。

## 查询约定

- 榜单默认选择按调度时间排序的最新批次。指定 `batch_id` 时，优先使用该期快照；属于该批次且尚无快照的内容使用主表指标。空批次返回空榜。
- `platforms` 支持重复传参或逗号分隔。单平台按流速排序，多平台按归一化分数排序，黑马榜按黑马倍数排序。
- 传入 `team_status` 即进入工作台，默认跨批次保留已跟进条目。显式指定 `board_type` 会同时应用该榜的热度门槛。战报取最近一个 `success` 或 `partial_failed` 批次，每个启用垂类最多三条。

## 环境变量

后端读取仓库根目录 `.env`，进程环境变量优先。完整配置样例见 [.env.example](.env.example)。

| 用途 | 配置 |
| --- | --- |
| 存储与演示 | `DATABASE_URL` 默认本地 SQLite。Compose 通过 `POSTGRES_PASSWORD` 构造容器内连接串。`MEDIA_STORAGE_DIR` 指定媒体目录，`AUTO_SEED_DEMO` 控制演示内容。 |
| 团队鉴权 | `JWT_SECRET` 签发 HS256 token，`JWT_EXPIRE_HOURS` 默认 72。`TEAM_USERS_JSON` 可用 JSON 数组替换全部默认账号，例如 `[{"username":"editor","password":"替换为团队密码","display_name":"编辑","role":"member"}]`。 |
| 前端访问 | `DASHBOARD_PUBLIC_URL` 用于战报深链。`CORS_ORIGINS` 为 JSON 数组，可设置 `["*"]`。`NEXT_PUBLIC_API_BASE_URL` 在同源 Compose 中使用 `/api/v1`，独立本地前端构建时使用 `http://localhost:8000/api/v1`。 |
| 采集预留 | `TIKHUB_BASE_URL`、`TIKHUB_API_KEY`、`MAX_SEARCH_PAGES_PER_KEYWORD=2`、`DAILY_TIKHUB_CALL_CAP=500`。TikTok 默认 `TIKTOK_PROVIDER=tikhub`，备援使用 `APIFY_API_TOKEN`。 |
| AI 预留 | `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`AI_FAST_MODEL`、`AI_STRONG_MODEL`、`MAX_AI_ITEMS_PER_BATCH=60`、`ASR_ENABLED=false`。 |
| Hermes 预留 | `HERMES_ENABLED=false`，`HERMES_MODE=cli`。按接入方式配置 `HERMES_TARGET_CHANNEL` 或 `HERMES_WEBHOOK_URL`、`HERMES_WEBHOOK_SECRET`。 |
