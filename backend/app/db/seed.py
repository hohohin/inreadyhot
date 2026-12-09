from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import (
    DEFAULT_FLOORS,
    Content,
    ContentNiche,
    ContentSnapshot,
    CrawlBatch,
    Niche,
    SeedCreator,
    TeamAnnotation,
)
from app.db.writes import insert_for

DEFAULT_NICHES = [
    {
        "slug": "jewelry",
        "name": "首饰",
        "positive_rules": "戒指、项链、耳饰、手链及发饰的工艺、穿搭、叠戴教程与送礼展示。",
        "negative_rules": "排除纯金价行情、黄金回收典当广告及无款式展示的批发喊单。",
        "platform_keywords": {
            "douyin": ["小众首饰", "叠戴手链"],
            "xiaohongshu": ["珍珠耳环", "首饰穿搭"],
            "wechat_channels": ["珠宝工艺", "饰品礼盒"],
            "tiktok": ["minimalist jewelry", "ring stack"],
        },
    },
    {
        "slug": "aroma",
        "name": "香薰",
        "positive_rules": "香薰蜡烛、藤条、车载香薰、融蜡灯与线香的使用场景、开箱及调香工艺。",
        "negative_rules": "排除化工香精原料批发、汽车空调维修除臭及与香氛无关的风景装修。",
        "platform_keywords": {
            "douyin": ["无火香薰", "融蜡灯"],
            "xiaohongshu": ["香薰蜡烛", "卧室香氛"],
            "wechat_channels": ["藤条香薰", "香氛礼盒"],
            "tiktok": ["scented candle", "reed diffuser"],
        },
    },
    {
        "slug": "pet_non_food",
        "name": "宠物用品(非食品)",
        "positive_rules": "展示非食品用品，如玩具、窝垫、猫爬架、胸背带、饮水机、喂食器硬件及洗护工具。",
        "negative_rules": "拦截所有猫粮、狗粮、主食罐头、冻干、零食、肉条、猫条、化毛膏、营养品等可食用商品。"
        "拦截无产品露出的纯萌宠日常、医疗科普及问诊。",
        "platform_keywords": {
            "douyin": ["猫爬架", "逗猫棒"],
            "xiaohongshu": ["宠物胸背带", "宠物饮水机"],
            "wechat_channels": ["宠物梳毛器", "宠物外出包"],
            "tiktok": ["cat tree", "dog harness"],
        },
    },
]


async def seed_default_niches(session: AsyncSession) -> None:
    """Insert missing slugs and preserve operator edits. Caller owns the transaction."""
    stmt = insert_for(session, Niche).values(DEFAULT_NICHES)
    await session.execute(stmt.on_conflict_do_nothing(index_elements=["slug"]))


@dataclass(frozen=True)
class DemoItem:
    platform: str
    content_id: str
    creator_uid: str
    nickname: str
    product: str
    hook: str
    scene: str
    niches: tuple[str, ...]
    units: int  # Each unit contributes 100 WE in the first snapshot.
    norm: int
    status: str
    image_post: bool = False
    rejected: bool = False


DEMO = (
    DemoItem(
        "wechat_channels",
        "1928374655647382910",
        "9827364512345678901",
        "一席香",
        "藤条香薰礼盒",
        "开盒时花瓣和藤条依次展开",
        "乔迁伴手礼",
        ("aroma",),
        6,
        89,
        "selected",
    ),
    DemoItem(
        "douyin",
        "7356000012345678901",
        "8356000012345678901",
        "金工手记",
        "可调节银戒",
        "微距展示戒臂收合",
        "日常叠戴",
        ("jewelry",),
        24,
        94,
        "reviewing",
    ),
    DemoItem(
        "xiaohongshu",
        "xhs-note-001",
        "xhs-studio-01",
        "两用设计室",
        "香氛吊坠",
        "四张拆解图展示吊坠内的香片",
        "通勤佩戴与补香",
        ("jewelry", "aroma"),
        5,
        98,
        "selected",
        image_post=True,
    ),
    DemoItem(
        "xiaohongshu",
        "xhs-video-002",
        "xhs-maker-02",
        "小屋改造",
        "壁挂猫爬架",
        "跟拍猫咪逐级跳上搁板",
        "小户型墙面",
        ("pet_non_food",),
        8,
        91,
        "new",
    ),
    DemoItem(
        "tiktok",
        "7415234567890123456",
        "7415234567890123999",
        "Trail Studio",
        "反光宠物胸背带",
        "车灯照亮胸背带的反光织带",
        "夜间遛狗",
        ("pet_non_food",),
        16,
        83,
        "produced",
    ),
    DemoItem(
        "douyin",
        "7356000012345678902",
        "8356000012345678902",
        "珍珠工坊",
        "巴洛克珍珠耳环",
        "转动耳饰展示不规则珠光",
        "婚礼穿搭",
        ("jewelry",),
        7,
        76,
        "new",
    ),
    DemoItem(
        "wechat_channels",
        "1928374655647382911",
        "9827364512345678902",
        "猫咪食记",
        "冻干猫粮",
        "猫碗中倒入冻干颗粒",
        "宠物喂食",
        ("pet_non_food",),
        9,
        90,
        "new",
        rejected=True,
    ),
)


def demo_images(root: Path) -> list[str]:
    directory = root / "demo"
    directory.mkdir(parents=True, exist_ok=True)
    urls = []
    for number, color in enumerate(("#385363", "#946851", "#51776a", "#856985"), start=1):
        name = f"study-{number}.svg"
        path = directory / name
        if not path.exists():
            path.write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480">'
                f'<rect width="640" height="480" fill="{color}"/>'
                f'<circle cx="{160 + 60 * number}" cy="220" r="96" fill="none" '
                'stroke="#f3eada" stroke-width="16"/>'
                f'<text x="32" y="435" font-size="24" fill="white">Demo / {number}</text></svg>',
                encoding="utf-8",
            )
        urls.append(f"/media/demo/{name}")
    return urls


async def seed_demo_data(session: AsyncSession, media_dir: str | Path | None = None) -> None:
    # The niche upsert obtains SQLite's writer lock before the empty-database check.
    await seed_default_niches(session)
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("LOCK TABLE crawl_batches IN SHARE ROW EXCLUSIVE MODE"))
    root = Path(media_dir or get_settings().media_storage_dir)
    if (
        await session.scalar(select(CrawlBatch.id).limit(1)) is not None
        or await session.scalar(select(Content.id).limit(1)) is not None
    ):
        # A restored database can point at a fresh media volume.
        if (
            await session.scalar(
                select(Content.id)
                .where(Content.cover_oss_url.like("/media/demo/study-%.svg"))
                .limit(1)
            )
            is not None
        ):
            demo_images(root)
        return

    images = demo_images(root)
    niches = {n.slug: n for n in (await session.scalars(select(Niche))).all()}
    now = datetime.now(UTC) - timedelta(minutes=30)
    latest = now.replace(hour=now.hour // 12 * 12, minute=0, second=0, microsecond=0)
    batches = []
    for hours in (24, 12, 0):
        scheduled = latest - timedelta(hours=hours)
        batch = CrawlBatch(
            batch_key=(scheduled + timedelta(hours=8)).strftime("%Y-%m-%d_%H"),
            scheduled_at=scheduled,
            started_at=scheduled,
            finished_at=scheduled + timedelta(minutes=30),
            status="success",
            platform_stats={
                p: {"fetched": sum(d.platform == p for d in DEMO)} for p in DEFAULT_FLOORS
            },
            ai_stats={"analyzed": len(DEMO), "relevant": sum(not d.rejected for d in DEMO)},
        )
        batches.append(batch)
    session.add_all(batches)
    await session.flush()

    for index, item in enumerate(DEMO):
        published = batches[0].scheduled_at - timedelta(hours=index + 3)
        cover = images[index % len(images)]
        content = Content(
            platform=item.platform,
            content_id=item.content_id,
            creator_uid=item.creator_uid,
            creator_nickname=item.nickname,
            content_type="image_post" if item.image_post else "video",
            source_type="search" if index % 2 == 0 else "seed",
            title=f"{item.product}｜{item.scene}",
            body_text=f"{item.hook}，记录实际使用效果。",
            hashtags=[item.product, item.scene],
            published_at=published,
            origin_url=f"https://example.org/demo/{item.platform}/{item.content_id}",
            cover_oss_url=images[0] if item.image_post else cover,
            media_oss_urls=images if item.image_post else [cover],
            ai_status="irrelevant" if item.rejected else "relevant",
            ai_reject_reason="宠物食品：冻干猫粮" if item.rejected else None,
            ai_product_type=None if item.rejected else item.product,
            ai_selling_points=[] if item.rejected else [item.product, item.scene],
            ai_visual_hook=None if item.rejected else item.hook,
            ai_target_scene=None if item.rejected else item.scene,
            ai_summary=None if item.rejected else f"{item.hook}，适合围绕{item.scene}跟拍。",
            ai_tags=[] if item.rejected else [item.product, item.scene],
            ai_analyzed_at=latest,
            latest_batch_id=batches[-1].id,
            first_seen_at=batches[0].scheduled_at,
        )
        session.add(content)
        await session.flush()
        for slug in item.niches:
            session.add(ContentNiche(content_pk_id=content.id, niche_id=niches[slug].id))
        median = max(DEFAULT_FLOORS[item.platform], item.units * 60)
        if not item.rejected:
            candidate = content.source_type == "search"
            creator = insert_for(session, SeedCreator).values(
                niche_id=niches[item.niches[0]].id,
                platform=item.platform,
                creator_uid=item.creator_uid,
                nickname=item.nickname,
                follower_count=item.units * 1900,
                median_we=median,
                median_updated_at=latest,
                status="candidate" if candidate else "active",
                discovered_from="auto_radar" if candidate else "manual",
            )
            await session.execute(
                creator.on_conflict_do_nothing(
                    index_elements=["platform", "creator_uid", "niche_id"]
                )
            )
        previous_we = 0
        for step, (multiple, batch) in enumerate(zip((1, 2, 4), batches, strict=True)):
            units = item.units * multiple
            we = 100 * units
            delta = we - previous_we
            velocity = round(delta / (index + 5 if step == 0 else 12), 2)
            norm = item.norm - (2 - step) * 12
            outlier = round(we / median, 2)
            session.add(
                ContentSnapshot(
                    content_pk_id=content.id,
                    batch_id=batch.id,
                    captured_at=batch.scheduled_at,
                    likes=52 * units,
                    comments=units,
                    collects=6 * units,
                    shares=3 * units,
                    plays=we * 15 if item.platform == "tiktok" else None,
                    weighted_engagement=we,
                    delta_we_12h=delta,
                    velocity_per_hour=velocity,
                    norm_velocity_score=norm,
                    outlier_score=outlier,
                )
            )
            previous_we = we
        content.latest_we, content.latest_velocity = we, velocity
        content.latest_norm_score, content.latest_outlier = norm, outlier
        session.add(
            TeamAnnotation(
                content_pk_id=content.id,
                status=item.status,
                assignee=None if item.status == "new" else "ops1",
                note=None if item.status == "new" else f"跟进{item.scene}选题",
                updated_by="admin",
                updated_at=latest,
            )
        )
    await session.flush()
