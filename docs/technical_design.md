# 社媒垂类消费品半日热点雷达 — 团队版技术方案文档

- **文档日期**：2026-12-09
- **适用团队**：内容运营与选品团队（多人协作）
- **覆盖平台**：抖音、小红书（**视频笔记 + 图文笔记双纳入**）、微信视频号、TikTok
- **覆盖领域**：首饰、香薰、宠物用品（**严格非食品**）
- **更新节拍**：每 12 小时一个半日批次（`08:00` / `20:00` 启动采集与 AI 研判，`08:30` / `20:30` 完成出榜）
- **最终呈现**：**自建视觉卡片流 Web 看板（Phase 1–3 核心交付）** + **Hermes Agent 群内推送与交互下钻（Phase 4 接入，本方案提前完成接口预留）**

---

## 一、项目背景、业务范围与相对旧方案的演进

### 1.1 业务核心目标
面向**首饰、香薰、宠物用品（非食品）**三个强视觉、强种草属性的消费品赛道，以**半天（12 小时）**为单位，从**抖音、小红书、微信视频号、TikTok** 四个平台中精准识别正在推荐流中起量的爆款视频与高热图文笔记，通过多模态 AI 完成去噪与卖点拆解，沉淀为团队可筛选、可标注、可追踪的半日热点看板，并在后期对接 Hermes Agent 实现早晚定时战报触达与评论区按需深挖。

### 1.2 相对旧方案（方案 B 初稿）的 4 项关键重构
本方案基于前期调研文档 [social_media_trend_radar_plan_b.md](file:///c:/Users/Hins/Downloads/social_media_trend_radar_plan_b.md)，结合团队真实业务与技术边界做了以下瘦身与纠偏：

| 对比维度 | 原方案 B 初稿 | 本落地技术方案（团队裁剪版） | 重构原因与收益 |
| :--- | :--- | :--- | :--- |
| **AI 编排与交互层** | 私有化部署重型 Dify（含多层容器、内置向量库与 Workflow） | **砍掉 Dify**：后端 Python 直调多模态大模型 API；对话下钻与推送后期交给 **Hermes Agent** | 团队已选定 Hermes Agent，再维护一套极占内存的 Dify 属于重复建设；Python 直调链路更短、可控性更强、Prompt 进 Git 版本管理 |
| **前端看板选型** | Metabase BI 工具直连数据库 | **自建轻量 Web 视觉看板**（Next.js + FastAPI） | 首饰、香薰、宠物品类依赖**大图卡片流、多图预览、平台/品类 Tab、团队状态标注**，BI 工具做视觉流与协作交互体验差 |
| **内容理解主引擎** | 本地 `faster-whisper` ASR 语音转写为主 | **多模态视觉模型（封面/多图 + 标题正文）为主**，云端 ASR 仅作按需补充 | 首饰佩戴、香薰氛围、萌宠用玩具大量为**纯 BGM/ASMR 无口播视频**，且小红书含大量图文、视频号媒体流加密；看图+文更准且绕开视频下载难题 |
| **算分与数据模型** | 单一 `HotScore` 混排 + 72h 全量刷新 + 视频表单一 `niche_id` | **跨平台分位数归一化 + 双榜分治（飙升榜/黑马榜）+ 精准二次追踪 + 多对多垂类关联** | 修复原公式 `Outlier` 权重倒挂导致低赞小号霸榜的漏洞，消除 72h 全量刷新带来的 API 费用爆炸，支持跨品类内容同时归属多个垂类 |

### 1.3 四平台内容形态与三品类业务边界

#### 四平台纳入范围
| 平台 | 纳入内容形态 | 核心互动信号 | 业务角色定位 |
| :--- | :--- | :--- | :--- |
| **抖音** | 短视频 | 点赞、评论、收藏、转发（公开接口无播放量） | 国内短视频实时趋势与直播/带货前哨 |
| **小红书** | **视频笔记 + 普通图文笔记**（双纳入，看板显式角标区分） | 点赞、评论、收藏（权重高）、转发 | 首饰/香薰高客单与颜值种草核心阵地 |
| **微信视频号** | 短视频 | 点赞、评论、转发、收藏（视接口返回情况） | 礼赠、居家消费与熟人社交裂变风向标 |
| **TikTok** | 短视频 | 点赞、评论、收藏、转发、播放量（`plays` 辅助参考） | 海外爆款款式与创意脚本的先行参考 |

#### 三品类正向聚焦与负向排除规则
1. **首饰**
   - **正向聚焦**：戒指、项链、耳饰、手链/手串、胸针、发饰、轻奢/设计师饰品、穿戴展示、叠戴教程、材质工艺（纯银/K金/珍珠/水晶/钛钢）、送礼与穿搭种草。
   - **负向排除**：纯国际金价/大盘行情播报、黄金回收/典当硬广、纯线下批发货盘喊麦（无款式与审美展示）。
2. **香薰**
   - **正向聚焦**：香薰蜡烛、无火香薰/藤条、车载香薰、融蜡灯、线香/塔香、香膏/固体香氛、助眠与居家氛围营造、送礼开箱、调香工艺与颜值容器展示。
   - **负向排除**：纯化工香精原料批发广告、汽车维修空调除臭教程（非香薰产品）、与香氛无关的纯风景/装修流水账。
3. **宠物用品（严格非食品）**
   - **正向聚焦**：宠物玩具（逗猫棒、发声玩具、漏食球、磨牙耐咬玩具）、窝垫/猫爬架、牵引绳/胸背带/外出包、猫砂盆/智能饮水机/自动喂食器（硬件）、宠物洗护清洁工具（梳子、吹水机、除毛器）、宠物服饰与配饰。
   - **负向排除（AI 强拦截）**：**所有猫粮、狗粮、主食罐头、冻干、零食、肉条、猫条、化毛膏/营养品等可食用商品**；纯宠物医疗问诊/绝育疫苗科普；完全无任何宠物用品露出或使用场景的纯晒萌宠日常。

---

## 二、总体技术架构与组件选型

### 2.1 系统五层架构与数据流

```mermaid
flowchart TB
    subgraph L1["1. 调度与四平台采集层（每 12 小时：08:00 / 20:00）"]
        S1["APScheduler / Cron 定时调度器"]
        A1["Douyin Adapter（TikHub App V3）"]
        A2["Xiaohongshu Adapter（TikHub App V2 视频+图文）"]
        A3["WeChat Channels Adapter（TikHub 视频号 V2 + 搜一搜）"]
        A4["TikTok Adapter（TikHub 主路径 / Apify 备援开关）"]
        M1["媒体转存服务（OSS / R2 / 本地静态卷防裂图）"]
    end

    subgraph L2["2. 数据存储与双榜算分层"]
        DB["PostgreSQL 16（配置 / 种子池 / 内容主表 / 多对多关联 / 12h 快照 / 团队标注）"]
        ENG["双榜算分与归一化引擎（WE + 12h Velocity + 跨平台分位数 + 懒加载 Outlier）"]
    end

    subgraph L3["3. 多模态 AI 研判层（漏斗分级）"]
        AI1["Stage 1：快多模态模型（封面/多图 + 标题正文 -> 语义去噪与垂类判定）"]
        AI2["Stage 2：强多模态模型（通过去噪 Top 内容 -> 卖点/钩子/场景拆解）"]
        ASR["按需云端 ASR（仅针对无视觉文字且具口播价值的候选视频，视频号跳过）"]
    end

    subgraph L4["4. 团队 Web 视觉看板层（Phase 1-3 核心交付）"]
        API["FastAPI 后端服务（REST API + 简易团队账号鉴权）"]
        WEB["Next.js 团队看板（半日飙升/黑马卡片流 · 12h 曲线 · 团队标注 · 种子池管理）"]
    end

    subgraph L5["5. Hermes Agent 集成层（Phase 4 后期接入，接口已预留）"]
        H1["定时简报推送（on_batch_complete -> hermes send / Webhook :8644）"]
        H2["群内交互下钻（@Hermes + TikHub MCP + 看板只读 API）"]
    end

    S1 --> A1
    S1 --> A2
    S1 --> A3
    S1 --> A4
    A1 --> M1
    A2 --> M1
    A3 --> M1
    A4 --> M1
    A1 --> DB
    A2 --> DB
    A3 --> DB
    A4 --> DB
    M1 -->|"写入永久封面/配图 URL"| DB
    DB --> ENG
    ENG -->|"每品类初筛 Top 15-20 候选"| AI1
    AI1 -->|"is_relevant = true"| AI2
    ASR -.->|"按需补充口播文本"| AI2
    AI2 -->|"结构化拆解回写"| DB
    DB <--> API
    API <--> WEB
    ENG -.->|"Phase 4：批次完成钩子"| H1
    API -.->|"Phase 4：/api/v1/digest/latest"| H1
    H2 -.->|"Phase 4：按需查评论/博主"| API
```

### 2.2 核心技术栈选型表

| 模块 | 选型方案 | 职责与选型理由 |
| :--- | :--- | :--- |
| **后端与调度** | Python 3.12 + FastAPI + SQLAlchemy 2.0 (async) + APScheduler | 统一承载采集任务、数学算分、AI 流水线与 Web API，单仓库易维护；支持异步并发拉取与断点隔离 |
| **核心数据库** | PostgreSQL 16 | 原生支持 JSONB（分平台关键词、多图 URL、AI 标签）、窗口函数（分位数归一化与中位数计算）与联合索引 |
| **媒体防裂图存储** | 阿里云 OSS / Cloudflare R2（或本地 Docker 静态挂载卷 + Nginx/Caddy） | 抖音/小红书/视频号/TikTok 外链普遍带短期签名防盗链，入库时即刻转存封面及前 3 张图文配图，彻底防看板裂图 |
| **AI 模型层** | 开放兼容的多模态大模型 API（快慢双模型路由） | Stage 1 用低成本快多模态模型（如 Gemini Flash / Qwen-VL-Plus / GPT-4o-mini）去噪；Stage 2 用强模型做爆款归因拆解 |
| **前端 Web 看板** | Next.js (App Router) + Tailwind CSS + Recharts | 支持高密度瀑布流/卡片流视觉展示、SSR 首屏与筛选状态 URL 分享（便于群推送直达当期批次） |
| **机器人（Phase 4）** | Nous Research **Hermes Agent** | 后期直接通过 `hermes send` 或 Gateway Webhook（默认端口 `8644`）推送半日简报，并挂载 TikHub MCP 做群内深度追查 |

---

## 三、四平台采集策略与 Adapter 适配器设计

### 3.1 统一适配器契约与核心工程规范
所有平台均实现统一的抽象基类 `PlatformAdapter`，屏蔽底层差异，向上输出标准化对象 `NormalizedContent`：

- **ID 字符串铁律**：所有平台的 `content_id`（如微信视频号 `object_id`、抖音 `aweme_id`、TikTok `item_id`）及 `creator_uid` **一律以 `TEXT/VARCHAR` 字符串解析与存储**，后端 JSON 序列化与前端 TypeScript 类型均禁止转为 `number`（防止超出 JavaScript 安全整数上限 `2^53 - 1` 导致精度丢失）。
- **容错隔离机制**：4 个平台按异步任务独立执行，**单平台超时、限流或部分博主接口报错，仅记录错误计数并重试（最多 2 次指数退避），绝不阻塞其余平台出榜**。
- **反查去重**：采集回来的批次 `content_id` 列表，统一用 `SELECT content_id FROM contents WHERE platform = :p AND content_id = ANY(:ids)` 反查数据库，禁止全表加载。

### 3.2 双轨采集与“精准二次追踪”策略
每半日批次（`08:00` 与 `20:00`）运行以下三步：

1. **轨道一：种子博主主页轮询（约占 70% 目标配额，低成本高精准）**
   - 每个「垂类 × 平台」初期配置 `20–50` 个垂直优质账号（三品类×四平台初期合计约 `240–400` 个活跃账号）。
   - 调用各平台“用户主页作品列表”接口拉取最近 `5–10` 条作品。
   - **关键省费点**：主页列表接口通常会直接返回最新点赞/评论/收藏/转发数，**拿到后直接写入本次快照，不对种子博主再逐条调用视频详情接口**。
2. **轨道二：垂类关键词日搜与榜单补充（约占 30% 目标配额，负责破圈发现）**
   - 每个垂类配置分平台核心关键词（中文词用于抖音/小红书/视频号，英文词用于 TikTok），每轮每个关键词**硬限制只拉前 1–2 页**，按“近 24 小时 / 近 7 天 + 最多点赞/最热”排序。
   - 优先保留未出现在种子池中的高互动新面孔内容。
3. **精准二次追踪（解决旧方案 72h 全量刷新烧钱问题）**
   - **旧方案漏洞**：对库内 72 小时内所有视频每半天全部刷新一遍，几天后就会累积上千条逐条查详情的接口开销。
   - **修正策略**：
     - 种子池博主的近期作品会随着每 12 小时的轨道一主页轮询**自动顺带获得最新快照**；
     - **仅对“轨道二（搜索/榜单）入库、发布在 72 小时内、且上轮互动已达到 `0.5 × 平台最低起量门槛` 的池外候选内容”**，在当前批次单独补调一次详情接口更新快照，每平台每半日上限控制在 50 条以内。

### 3.3 四平台采集实现与防坑明细

| 平台 | 主路径接口体系 | 图文/视频处理与核心防坑点 |
| :--- | :--- | :--- |
| **抖音** | TikHub 国内直连 `api.tikhub.dev`：<br>- 轨道一：App V3 用户主页作品<br>- 轨道二：抖音搜索 + 垂类热点榜（Billboard） | 1. 搜索接口单价约 `0.01 美元/次`，严格限制翻页深度（每词前 1–2 页）并支持部分长尾词仅在晚间批次搜索。<br>2. 公开接口**不直接返回播放量**，统一以加权互动分计算增速与异常值。 |
| **小红书** | TikHub `app_v2`：<br>- 轨道一：博主笔记列表<br>- 轨道二：`GET /api/v1/xiaohongshu/app_v2/search_notes`（`time_filter="一天内"`，`sort_type` 轮换 `"popularity_descending"` 与 `"collect_descending"`） | 1. **`note_type` 设为 `"不限"`**（或分别筛选 `"视频笔记"` 与 `"普通笔记"`），确保**视频与图文双纳入**。<br>2. 若需要翻第 2 页，必须透传首轮返回的 `search_id` 与 `search_session_id`。<br>3. 小红书**收藏数（`collects`）是极强的消费种草信号**，权重需重点保留。<br>4. 对图文笔记，除封面外**额外转存前 3–4 张正文配图**并抓取完整 `body_text`，供多模态模型直接看图研判卖点。 |
| **微信视频号** | TikHub 微信 V2 体系：<br>- 轨道一：`wechat_channels/v2` 主页作品（使用 `v2_xxx@finder` 格式 `username`）<br>- 轨道二：`POST /api/v1/wechat_search/v2/fetch_search`（`business_type="video"`，`publish_time="day"`，`sort="hot"`）+ `POST /api/v1/wechat_channels/v2/fetch_video_detail` | 1. **两阶段省费流程**：搜一搜返回的条目通常只含 `export_id` 和基础标题/摘要，不含明文 `object_id` 与完整统计。先在内存里按标题关键字过滤明显无关结果并去重，**仅对候选条目调用 `fetch_video_detail`（传入 `export_id`）** 换取明文 `object_id` 与完整互动字段。<br>2. 微信风控链路较长，HTTP 客户端超时时间**必须设为 `>= 30s`**。<br>3. 视频号视频下载地址存在防盗链与加密密钥（`decode_key`），**工程上不强行下载解密视频流**，统一转存封面图 + 标题描述供多模态模型分析。 |
| **TikTok** | 主路径：TikHub TikTok API（用户主页 + 关键词搜索）；<br>备援开关：Apify Adapter（如 `Viral Outlier Finder` 类商业 Actor） | 1. 关键词使用英文及海外高频垂类词（如 `minimalist jewelry`、`scented candle`、`interactive dog toy`、`cat litter box`）。<br>2. TikTok 接口直接返回 `plays`（播放量），存入快照表 `plays` 字段，供看板辅助筛选（但不破坏四平台统一互动分排序）。<br>3. 接口层保留 `TIKTOK_PROVIDER=tikhub\|apify` 环境变量，海外风控波动时可秒级热切。 |

---

## 四、核心数据模型设计（PostgreSQL 16）

针对原方案中 `videos` 表将 `niche_id` 设为单列导致“同一条爆款不能跨垂类归属”以及缺少团队协作表的问题，重新设计以下 7 张核心表。

### 4.1 表关系总览
- `niches`：垂类配置（首饰、香薰、宠物用品-非食品），内含正负向 AI 规则、分平台关键词与分平台最低起量门槛。
- `seed_creators`：种子博主池，支持 `active`（正式监控）、`candidate`（系统发现的黑马待审核）、`paused`（暂停）。
- `contents`：统一内容主表（兼容视频与小红书图文），以 `(platform, content_id)` 全局唯一。
- `content_niches`：内容与垂类多对多关联表，彻底解决跨领域内容归属冲突。
- `content_snapshots`：每 12 小时批次的时序快照，记录互动数、12h 增量、流速、平台内归一化得分与 Outlier 倍数。
- `crawl_batches`：半日批次主记录，记录 4 平台运行状态与耗费统计，驱动看板健康页与后续 Hermes 推送。
- `team_annotations`：团队协作标注表，记录跟进状态、负责人与运营备注。

### 4.2 完整建表 DDL

```sql
-- 1. 兴趣垂类配置表
CREATE TABLE niches (
    id                  SERIAL PRIMARY KEY,
    slug                VARCHAR(64) NOT NULL UNIQUE,      -- 'jewelry' | 'aroma' | 'pet_non_food'
    name                VARCHAR(100) NOT NULL,            -- 首饰 / 香薰 / 宠物用品(非食品)
    positive_rules      TEXT NOT NULL,                    -- AI 正向判定准则
    negative_rules      TEXT NOT NULL,                    -- AI 负向排除准则（如宠物食品拦截）
    platform_keywords   JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- 示例: {"douyin": ["小众首饰","珍珠耳环"], "xiaohongshu": [...], "wechat_channels": [...], "tiktok": ["minimalist jewelry"]}
    platform_floor_we   JSONB NOT NULL DEFAULT '{"douyin": 1500, "xiaohongshu": 400, "wechat_channels": 300, "tiktok": 2000}'::jsonb,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. 种子博主池（含黑马候选反哺）
CREATE TABLE seed_creators (
    id                  SERIAL PRIMARY KEY,
    niche_id            INT NOT NULL REFERENCES niches(id) ON DELETE CASCADE,
    platform            VARCHAR(32) NOT NULL,             -- 'douyin' | 'xiaohongshu' | 'wechat_channels' | 'tiktok'
    creator_uid         VARCHAR(128) NOT NULL,            -- 严格字符串
    nickname            VARCHAR(128),
    avatar_oss_url      TEXT,
    profile_url         TEXT,
    follower_count      BIGINT NOT NULL DEFAULT 0,
    median_we           NUMERIC(14, 2) NOT NULL DEFAULT 0,-- 近 10-20 条作品加权互动中位数
    median_updated_at   TIMESTAMPTZ,
    status              VARCHAR(24) NOT NULL DEFAULT 'active', -- 'active' | 'candidate' | 'paused'
    discovered_from     VARCHAR(32) NOT NULL DEFAULT 'manual', -- 'manual' | 'auto_radar'
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (platform, creator_uid, niche_id)
);

-- 3. 半日批次任务状态表
CREATE TABLE crawl_batches (
    id                  BIGSERIAL PRIMARY KEY,
    batch_key           VARCHAR(32) NOT NULL UNIQUE,      -- 如 '2026-12-09_08' 或 '2026-12-09_20'
    scheduled_at        TIMESTAMPTZ NOT NULL,
    started_at          TIMESTAMPTZ,
    finished_at         TIMESTAMPTZ,
    status              VARCHAR(24) NOT NULL DEFAULT 'running', -- 'running' | 'success' | 'partial_failed' | 'failed'
    platform_stats      JSONB NOT NULL DEFAULT '{}'::jsonb,     -- 记录各平台抓取条数、耗时、错误摘要与 API 调用次数
    ai_stats            JSONB NOT NULL DEFAULT '{}'::jsonb,     -- 记录入漏斗条数、去噪通过条数、Token 消耗
    digest_sent_at      TIMESTAMPTZ                             -- 预留给 Phase 4 Hermes 推送防重入标记
);

-- 4. 内容主表（视频 + 图文统一建模）
CREATE TABLE contents (
    id                  BIGSERIAL PRIMARY KEY,
    platform            VARCHAR(32) NOT NULL,
    content_id          VARCHAR(128) NOT NULL,            -- 严格字符串，防大整数精度丢失
    content_type        VARCHAR(24) NOT NULL DEFAULT 'video', -- 'video' | 'image_post'
    creator_uid         VARCHAR(128) NOT NULL,
    creator_nickname    VARCHAR(128),
    source_type         VARCHAR(24) NOT NULL,             -- 'seed' | 'search' | 'billboard'
    title               TEXT,
    body_text           TEXT,                             -- 图文正文 / 视频简介
    hashtags            JSONB NOT NULL DEFAULT '[]'::jsonb,
    published_at        TIMESTAMPTZ,
    origin_url          TEXT,
    cover_oss_url       TEXT,                             -- 转存后的永久封面地址
    media_oss_urls      JSONB NOT NULL DEFAULT '[]'::jsonb, -- 小红书图文前 3-4 张转存图片地址
    asr_transcript      TEXT,                             -- 仅按需补充时写入
    -- AI 研判结果字段
    ai_status           VARCHAR(24) NOT NULL DEFAULT 'pending', -- 'pending' | 'relevant' | 'irrelevant' | 'failed'
    ai_reject_reason    TEXT,
    ai_product_type     VARCHAR(100),                     -- 如 '925银碎银子手链' / '大豆蜡杯装香薰' / '自动感应猫砂盆'
    ai_selling_points   JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_visual_hook      TEXT,                             -- 前 3 秒画面 / 首图吸睛钩子
    ai_target_scene     TEXT,                             -- 人群与消费场景
    ai_summary          TEXT,                             -- 一句话核心看点与跟拍建议
    ai_tags             JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_analyzed_at      TIMESTAMPTZ,
    -- 最新快照冗余字段（加速看板主列表排序）
    latest_batch_id     BIGINT REFERENCES crawl_batches(id),
    latest_we           NUMERIC(14, 2) NOT NULL DEFAULT 0,
    latest_velocity     NUMERIC(14, 2) NOT NULL DEFAULT 0,
    latest_norm_score   NUMERIC(6, 2) NOT NULL DEFAULT 0, -- 0-100 跨平台归一化分数
    latest_outlier      NUMERIC(10, 2) NOT NULL DEFAULT 0,
    first_seen_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (platform, content_id)
);

-- 5. 内容与垂类多对多关联表
CREATE TABLE content_niches (
    content_pk_id       BIGINT NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    niche_id            INT NOT NULL REFERENCES niches(id) ON DELETE CASCADE,
    match_source        VARCHAR(24) NOT NULL DEFAULT 'crawl', -- 'crawl' | 'ai_reclassified'
    confidence          NUMERIC(4, 2) NOT NULL DEFAULT 1.00,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (content_pk_id, niche_id)
);

-- 6. 12 小时时序快照表
CREATE TABLE content_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    content_pk_id       BIGINT NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    batch_id            BIGINT NOT NULL REFERENCES crawl_batches(id) ON DELETE CASCADE,
    captured_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    likes               BIGINT NOT NULL DEFAULT 0,
    comments            BIGINT NOT NULL DEFAULT 0,
    collects            BIGINT NOT NULL DEFAULT 0,
    shares              BIGINT NOT NULL DEFAULT 0,
    plays               BIGINT,                           -- TikTok 等有播放量的平台选填
    weighted_engagement NUMERIC(14, 2) NOT NULL,
    delta_we_12h        NUMERIC(14, 2) NOT NULL DEFAULT 0,
    velocity_per_hour   NUMERIC(14, 2) NOT NULL DEFAULT 0,
    norm_velocity_score NUMERIC(6, 2) NOT NULL DEFAULT 0,
    outlier_score       NUMERIC(10, 2) NOT NULL DEFAULT 0,
    UNIQUE (content_pk_id, batch_id)
);

-- 7. 团队协作标注表（一人一条或内容级最新状态+备注日志）
CREATE TABLE team_annotations (
    id                  BIGSERIAL PRIMARY KEY,
    content_pk_id       BIGINT NOT NULL UNIQUE REFERENCES contents(id) ON DELETE CASCADE,
    status              VARCHAR(24) NOT NULL DEFAULT 'new', -- 'new' | 'reviewing' | 'selected' | 'produced' | 'ignored'
    assignee            VARCHAR(64),
    note                TEXT,
    updated_by          VARCHAR(64) NOT NULL,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 核心查询索引
CREATE INDEX idx_contents_board_main ON contents (ai_status, published_at DESC, latest_norm_score DESC);
CREATE INDEX idx_contents_platform_outlier ON contents (platform, ai_status, latest_outlier DESC);
CREATE INDEX idx_content_niches_niche ON content_niches (niche_id, content_pk_id);
CREATE INDEX idx_snapshots_batch ON content_snapshots (batch_id, norm_velocity_score DESC);
CREATE INDEX idx_seed_creators_lookup ON seed_creators (platform, status, niche_id);
```

---

## 五、双榜热度算法、跨平台归一化与种子池反哺

### 5.1 消费品加权互动分（WE）
针对消费品“**收藏 = 强购买意向/种草保存，转发 = 社交裂变**”的特点，定义基础加权互动分：

$$\text{WE} = \text{点赞} \times 1 + \text{评论} \times 3 + \text{收藏} \times 5 + \text{转发} \times 5$$

- **字段缺失降级**：若个别平台某类接口未返回 `collects`（例如部分视频号搜索返回体），则该平台自动使用归一化后的替代权重（如 `点赞×1 + 评论×3 + 转发×6`），并在配置中独立声明。

### 5.2 半日流速（Velocity）与冷启动平滑
设当前快照时间为 $t$，同一条内容上一期快照时间为 $t_{\text{prev}}$，实际间隔小时数为 $\Delta h = \max((t - t_{\text{prev}})\text{小时}, 1)$：

1. **已有前序快照的内容（标准 12h 差分）**：
   $$\Delta \text{WE}_{12\text{h}} = \max(\text{WE}_t - \text{WE}_{t_{\text{prev}}},\; 0)$$
   $$\text{Velocity} = \frac{\Delta \text{WE}_{12\text{h}}}{\Delta h}$$
2. **首次入库的新内容（冷启动脉冲防虚高）**：
   - 若直接用 `WE / max(距发布小时数, 1)`，刚发 1 小时拿到 500 互动的内容算出来是 `500/h`，会秒杀成熟爆款。
   - **修正为平滑分母**：
     $$\text{Velocity}_{\text{init}} = \frac{\text{WE}_t}{\max(\text{距发布小时数} + 2,\; 4)}$$
   - 且所有榜单强制限制：`published_at >= NOW() - INTERVAL '72 hours'`，确保永远展示“正在发酵的新内容”。

### 5.3 跨平台分位数归一化（解决量级悬殊）
抖音/TikTok 与小红书/视频号的互动量级天然不在同一量纲。在每个平台内部，取当前批次及近 7 天窗口内的有效候选 `Velocity` 分布，采用**对数分位数映射**将各平台流速统一映射到 `[0, 100]` 区间：

$$\text{NormScore} = 100 \times \frac{\ln(1 + \text{Velocity}) - P_{5,\text{platform}}}{\max(P_{99,\text{platform}} - P_{5,\text{platform}},\; 1)}$$

（结果截断到 `[0, 100]`）。这样在看板勾选“全平台混看”时，小红书和视频号的高热笔记不会被抖音大盘数据完全淹没；切换到单平台视角时，仍可直接展示真实的 `12h 增量` 与 `每小时流速`。

### 5.4 双榜分治（彻底取代旧 `HotScore`）
砍掉原方案中权重倒挂的单一 `HotScore`，在看板与战报中提供**两个定位清晰、互不干扰的榜单**：

1. **半日飙升榜（Trending Radar）——“这 12 小时里绝对热度蹿得最快的内容”**
   - **入榜硬门槛（宁缺毋滥）**：
     - 发布时间 $\le 72$ 小时；
     - `ai_status = 'relevant'`；
     - `WE >= platform_floor_we[platform]`（建议初始兜底值：抖音 `1500`、小红书 `400`、微信视频号 `300`、TikTok `2000`，可在管理后台按垂类微调）。
   - **排序**：全平台视图按 `latest_norm_score` 降序；单平台视图按 `latest_velocity` 降序。
   - 若某小众垂类当期达标条目不足（甚至为 0），直接提示“本半日该领域无明显起量内容”，绝不拿低赞凑数。

2. **破圈黑马榜（Outlier Radar）——“小号/腰部号跑出远超平时水平的内容”**
   - **基线获取（懒加载省费策略）**：
     - 来自 `seed_creators` 的作品：直接读取库内每 7 天更新一次的 `median_we`；
     - 来自轨道二（搜索/榜单）的新账号作品：**先按 `Velocity` 取每平台前 20 条候选，再按需调用一次“该博主近 10 条作品”接口计算历史中位数**并缓存至 `seed_creators`（或短期缓存 7 天），避免对池外成千上万个无关作者全量拉主页。
   - **计算公式与入榜条件**：
     $$\text{Outlier} = \frac{\text{WE}}{\max(\text{博主近 10-20 条中位数 } \text{WE},\; \text{platform\_floor\_we[platform]})}$$
   - **硬门槛**：必须同时满足 `WE >= platform_floor_we[platform]` 且 `Outlier >= 3.0`，按 `Outlier` 降序排列（彻底杜绝只有几十赞却因分母为 1 而排第一的噪音）。

### 5.5 黑马账号自动反哺种子池
- 每次批次算分完成后，系统自动扫描近 14 天内**在轨道二被捕获、且累计有 $\ge 2$ 条内容达到入榜门槛的非种子账号**。
- 自动写入 `seed_creators`（设置 `status = 'candidate'`，`discovered_from = 'auto_radar'`），团队运营在 Web 看板“候选黑马博主”列表里点击**「通过入池」**即可转为正式 `active` 种子账号。

---

## 六、多模态 AI 研判流水线（视觉为主 + 严格品控）

### 6.1 漏斗配额设计
每半日仅把数学初筛后的候选内容送入 AI，严格控费：
- **初筛入池规则**：每个垂类按「`norm_velocity_score` 前 12 条 + `Outlier` 前 8 条（去重）」抽取，**每垂类最多 15–20 条，三垂类合计每半日最多 45–60 条**进入 AI 阶段。
- **增量去重缓存**：如果一条内容在 12 小时前的上一批次已经通过 AI 拆解（`ai_analyzed_at IS NOT NULL`），且本轮只是常规热度更新，**直接复用已有 AI 拆解结果，不重复花 Token**。

### 6.2 两阶段分级调用（Fast Filter + Deep Breakdown）

#### Stage 1：快多模态语义去噪（低价快模型）
- **输入材料**：
  - 视频内容：转存后的封面图 + `title` + `body_text` + `hashtags` + 博主昵称；
  - 小红书图文内容：转存后的**前 3 张正文配图** + `title` + `body_text` + `hashtags`。
- **提示词约束（含垂类规则注入）**：将 `niches.positive_rules` 与 `niches.negative_rules` 注入系统提示词，要求模型输出严格 JSON：
  ```json
  {
    "is_relevant": true,
    "matched_niche_slugs": ["pet_non_food"],
    "reject_reason": "",
    "confidence": 0.92
  }
  ```
- **宠物用品（非食品）强规则示例**：
  > “只要内容主体在推销、测评或展示猫粮、狗粮、主食罐头、冻干、零食、营养补充剂，或者仅仅是无任何宠物周边用品出镜的纯萌宠日常/医疗科普，一律判定 `is_relevant: false`，并在 `reject_reason` 中注明 `宠物食品` 或 `无产品露出`。”

#### Stage 2：强多模态电商/运营拆解（仅针对 Stage 1 通过的约 25–35 条内容）
- **输入材料**：封面/多图 + 标题正文 + 当前互动趋势数据（如 `12h 增速`、`Outlier 倍数`、`是否图文`）。
- **结构化输出（回写 `contents` 表）**：
  - `ai_product_type`：具体细分单品（如“钛钢防水叠戴手链”“铃兰无火藤条香薰”“自动打包封闭猫砂盆”）；
  - `ai_selling_points`：2–3 个核心卖点标签（如 `["防水不掉色", "送礼高级感礼盒", "小众设计师款"]`）；
  - `ai_visual_hook`：画面或首图最吸睛的视觉钩子（如“黑底微距光影展示戒面火彩，前 2 秒强对比切入”）；
  - `ai_target_scene`：目标人群与种草场景（如“租房独居女性卧室助眠 / 50–150 元伴手礼”）；
  - `ai_summary`：一句话总结“为什么这条这半天能起量 + 团队可参考的复刻切入点”；
  - `ai_tags`：2–4 个标准化子标签，用于看板趋势统计。

#### 云端 ASR 的按需触发原则
- **默认关闭全量 ASR**：视频号跳过视频下载；小红书图文无语音；90% 以上的首饰/香薰/宠物玩具展示靠视觉+标题即可准确判断。
- 仅当平台为抖音/TikTok、内容在 Stage 1 被判定“疑似口播测评但标题和封面信息过少（`confidence < 0.75`）”时，才对单条触发一次轻量云端 ASR 补充文案后重跑 Stage 2。

---

## 七、团队自建 Web 看板与后端 API 设计

### 7.1 核心页面视图（Next.js）

1. **半日热点双榜首页（默认工作台）**
   - **顶部筛选栏**：批次切换（默认最新半日批次 `今天 08:30` / `昨晚 20:30`）、垂类 Tab（`全部` / `首饰` / `香薰` / `宠物用品(非食品)`）、平台多选（`抖音` / `小红书` / `视频号` / `TikTok`）、形态筛选（`全部` / `视频` / `图文`）、榜单模式切换（`半日飙升榜` vs `破圈黑马榜`）。
   - **视觉卡片流（3–4 列响应式）**：每张卡片呈现转存后的高清封面（小红书图文带“图文”角标与多图预览指示）、平台徽章、AI 识别出的细分品名、12h 增量与 Outlier 倍数、AI 一句话看点、团队当前标记状态（`待看 / 可跟拍 / 已忽略`）及原链接直达按钮。
2. **右侧详情抽屉（点击任意卡片展开）**
   - 展示多图轮播（小红书图文）或高清封面 + 完整标题正文；
   - **Recharts 12 小时成长折线图**：基于 `content_snapshots` 画出该视频自首次入库以来的连续每半日互动爬坡曲线，一眼区分“刚起坡”还是“见顶回落”；
   - 完整 AI 卖点拆解（钩子、卖点、目标场景）与团队协作操作区（修改状态、指派负责人、填写跟拍灵感备注）。
3. **团队选题协作池（看板/列表视图）**
   - 集中展示所有被团队标为 `reviewing`（待拆解）、`selected`（确认跟拍/选品）、`produced`（已复刻产出）的内容，支持按负责人和垂类导出 CSV 复盘。
4. **种子池与配置管理台**
   - 维护三品类的关键词、平台最低起量门槛 `platform_floor_we`、AI 正负向提示词；
   - 管理 `active` 种子博主，以及一键审核系统推荐的 `candidate`（候选黑马博主）。
5. **批次健康监控页**
   - 展示最近 14 天每个半日批次的 4 平台运行状态（成功/部分失败）、抓回条数、AI 去噪通过率与当日 TikHub 接口调用次数。

### 7.2 核心后端 REST API 清单（FastAPI）

| 方法与路径 | 用途说明 |
| :--- | :--- |
| `GET /api/v1/batches` | 获取历史半日批次列表与最新批次健康摘要 |
| `GET /api/v1/contents` | 看板主查询：支持 `batch_id`、`niche`、`platforms`、`content_type`、`board_type`（`trending`\|`outlier`）、`team_status`、`q` 搜索与分页 |
| `GET /api/v1/contents/{id}` | 获取单条内容完整 AI 拆解、图文多图 URL、多期 `snapshots` 时序曲线与团队标注 |
| `PATCH /api/v1/contents/{id}/annotation` | 更新团队跟进状态（`new`/`reviewing`/`selected`/`produced`/`ignored`）、负责人与备注 |
| `GET /api/v1/creators` & `POST /api/v1/creators/{id}/approve` | 查询正式/候选种子博主列表，一键将黑马候选博主转正入池 |
| `GET/PATCH /api/v1/niches/{slug}` | 在线调整垂类关键词、正负向 AI 规则与各平台起量门槛 |
| `GET /api/v1/digest/latest` | **专为 Phase 4 Hermes Agent 预留**：返回最新已完成批次按三品类分组的 Top 3 精选简报 JSON + 对应看板直达深链 |

### 7.3 团队账号与轻权限
- 采用轻量 JWT 账号体系（后台预置 3–10 个团队成员账号即可，无需复杂 RBAC），主要用于在 `team_annotations` 中准确记录**谁**把某条视频标为了“可跟拍”以及指派给谁。

---

## 八、Hermes Agent 后期集成预留设计（Phase 4）

> [!NOTE]
> 本模块按你的节奏**暂缓至 Phase 4 实施**；但在 Phase 1–3 编码时，后端会直接把以下两个标准接入点留好，后续接入时无需重构主系统。

### 8.1 定时半日战报推送（零 Token 消耗为主）
- **触发时机**：每个半日批次在算分与 AI 回写全部完成后（约 `08:30` / `20:30`），检查 `crawl_batches.digest_sent_at IS NULL`，触发 `on_batch_complete(batch_id)` Hook。
- **两种可选推送通道（通过环境变量开关切换）**：
  1. **直接命令推送（推荐，零 LLM Token 消耗）**：后端调用 `hermes send --to <target_channel>` 将渲染好的 Markdown 战报直接发送到团队工作群；
  2. **事件驱动 Webhook（若需 Hermes 二次润色）**：后端向 Hermes Gateway（默认 `http://hermes-gateway:8644/webhook/trend-radar`，携带 `HMAC` 签名）POST 当期 `/api/v1/digest/latest` 的轻量摘要，由 Hermes Agent 组织语言后投递到群。
- **推送内容结构**：按 **首饰 / 香薰 / 宠物用品(非食品)** 分三段，每段列出 Top 3 起量视频（平台 + 图文/视频标识 + 12h 增量/黑马倍数 + AI 一句话卖点 + 原链接），底部附**本次批次筛选好参数的 Web 看板直达链接**（如 `https://radar.yourteam.com/?batch=2026-12-09_08`）。

### 8.2 群内交互式下钻（Phase 4 可选增强）
- 后期在 Hermes Agent 中配置两个轻能力即可让团队直接在群里深挖：
  1. **挂载看板只读 Skill**：让 `@Hermes` 可以查询 `/api/v1/contents/{id}`，回答“今天香薰类被团队标成待跟拍的有哪些？”；
  2. **挂载 TikHub MCP**：当团队在战报里对某条视频感兴趣时，直接在群里问 `@Hermes 拉一下这条视频的高赞评论，大家主要在问留香时间还是价格？`，仅在人工需要时按需拉取评论区，平时完全不花评论接口费用。

---

## 九、部署架构、成本控费与分阶段实施路线图

### 9.1 单机 Docker Compose 推荐配置
因为砍掉了高内存占用的 Dify 与 Metabase，整套系统**1 台 4 核 8G 云服务器**即可非常充裕地稳定运行：
- `postgres`（PostgreSQL 16，持久化数据卷）
- `backend`（FastAPI + APScheduler 采集与 AI 调度进程）
- `web`（Next.js 前端看板）
- `caddy` / `nginx`（HTTPS 反向代理 + 静态图片目录代理；若封面改用阿里云 OSS / Cloudflare R2，则连本地静态磁盘带宽也一并省去）

### 9.2 成本结构与熔断护栏
1. **TikHub API 费用控制与熔断**：
   - 主页轮询单价低；主要费用集中在关键词搜索（尤其是抖音搜索约 `0.01 美元/次`）和视频号二次详情换取。
   - **代码级硬护栏**：在配置文件中设置 `MAX_SEARCH_PAGES_PER_KEYWORD = 2` 与 `DAILY_TIKHUB_CALL_CAP`（每日总调用上限），触达上限自动跳过非核心关键词搜索并告警，保证种子池基础更新不中断。
2. **多模态大模型费用控制**：
   - 借助“每半日最多 45–60 条进 Stage 1 + 仅新内容分析 + 快慢模型分级”，每日总调用次数极低；同时在配置中设置 `MAX_AI_ITEMS_PER_BATCH = 60` 硬上限。
3. **媒体存储费用**：
   - 仅转存封面图与小红书图文前 3–4 张压缩缩略图（单批约 100–200 张图，单张 100KB 左右，一个季度仅数 GB），存储成本几乎可忽略。

### 9.3 四阶段实施排期（共约 9–13 天可全链路收口）

| 阶段 | 预计耗时 | 核心交付物 | 验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 1：数据底座与四平台采集** | 3–4 天 | PostgreSQL 建表、媒体转存服务、4 平台 Adapter、双轨采集 + 精准二次追踪 + 双榜算分引擎 | 连续跑通早晚 2 个以上半日批次；视频号 `object_id` 字符串无截断、小红书视频与图文双入库、封面无裂图、无重复记录 |
| **Phase 2：多模态 AI 研判流水线** | 2–3 天 | Stage 1 语义去噪 + Stage 2 消费品卖点拆解、宠物非食品拦截规则调优、按需 ASR 开关 | 随机抽检 30 条入库与剔除结果，宠物食品拦截准确率达标，AI 输出稳定结构化回写数据库 |
| **Phase 3：团队 Web 视觉看板** | 3–4 天 | Next.js 双榜视觉卡片流、详情抽屉与 12h 增长曲线、团队状态标注、种子池管理与黑马审核台 | 团队成员可通过浏览器按品类/平台/批次浏览热点、标注跟拍状态，并能一键审核入池新博主 |
| **Phase 4：Hermes Agent 集成** | 1–2 天 | 启用 `on_batch_complete` 推送至 Hermes（`hermes send` / Webhook）、按需配置 Hermes 群内查询与 TikHub MCP | 每日 `08:30` / `20:30` 团队群准时收到带看板直达链接的三品类战报 |

### 9.4 启动 Phase 1 前需准备的 4 项输入
1. **TikHub API Key**（及少量测试充值额度；如需 TikTok 备援再补充 Apify Token）；
2. **多模态大模型 API Key**（支持图像输入与 JSON 结构化输出的任意主流接口，如 Gemini / 通义千问 VL / OpenAI 兼容接口）；
3. **3 个垂类的首批启动词包与初始种子账号**（每品类×平台先准备 10–15 个头部/腰部标杆账号 + 5–8 个核心关键词即可启动冷启动，后续靠黑马反哺滚雪球）；
4. **部署环境偏好**（先本地跑通原型，还是直接部署到团队云服务器 + OSS/R2 域名）。
