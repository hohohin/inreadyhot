# 运营帮帮开发约定

## 分支与工作树

`main` 用于发布，禁止直接提交。`dev` 用于集成。功能开发从 `dev` 建立 `codex/<功能名>` 分支，在主仓库目录以外的独立 Git worktree 中完成。开始前用 `git status --short --branch` 和 `git worktree list` 确认所在轨道，按任务白名单修改文件，验收后通过 `dev` 集成。

## 仓库结构

- `backend/app/db/` 管理 SQLAlchemy 模型、会话与种子数据，`backend/alembic/` 保存独立的迁移历史。变更表、约束或索引时同步更新模型和迁移，并验证升降级。
- `backend/app/schemas/` 定义冻结的 REST 输入输出，`backend/app/api/` 实现 `/api/v1`，`backend/tests/` 验证数据库和接口契约。
- `backend/app/adapters/`、`backend/app/engine/`、`backend/app/services/` 属于采集、计算和服务轨道。`web/` 属于 Next.js 看板轨道。
- 调整平台范围、榜单门槛、数据结构或战报时，查阅 `docs/technical_design.md` 的对应章节。部署入口在根目录的 Compose 和 Caddy 配置。

## 数据铁律

- 平台 `content_id` 与 `creator_uid` 从采集、存库、Pydantic 到 JSON 与 TypeScript 全程使用字符串。保留前导零，拒绝数值输入。用超过 JS 安全整数上限的字符串做往返测试。关联表使用独立的内部主键 `content_pk_id`。
- 小红书同时纳入 `video` 和 `image_post`，图文保留多图顺序。
- `pet_non_food` 仅纳入非食品用品。拦截所有可食用商品，以及无用品露出的萌宠日常和医疗科普。

## 本地检查

安装开发依赖后在仓库根目录运行 `python -m pytest backend/tests` 和 `ruff check backend/app backend/tests`。前端轨道集成后，在 `web/` 运行 `npx tsc --noEmit` 和 `npm run build`。若 `package.json` 定义了 lint 脚本，同时运行 `npm run lint`。
