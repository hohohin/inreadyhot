import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select

from app.adapters import AdapterRegistry, MediaArchiver, MockPlatformAdapter
from app.db.models import Content, ContentNiche, ContentSnapshot, CrawlBatch, Niche, SeedCreator
from app.engine import ContentType, NormalizedContent, Platform, SourceType
from app.main import create_app
from app.services import AIPipeline, run_half_day_batch

NOW = datetime(2026, 12, 9, 0, tzinfo=UTC)
NEXT = NOW + timedelta(hours=12)
UID = "000900719925474099344"
POST = "000900719925474099377"
XHS = Platform.XIAOHONGSHU
API = "/api/v1"


def post(platform, post_id=POST, *, uid=UID, title="猫爬架", likes=4000, age=2):
    return NormalizedContent(
        platform=platform,
        content_id=post_id,
        creator_uid=uid,
        title=title,
        creator_nickname="用品测评",
        published_at=NOW - timedelta(hours=age),
        content_type=ContentType.IMAGE_POST if platform == XHS else ContentType.VIDEO,
        likes=likes,
        origin_url="https://post.test/" + post_id,
        cover_url="https://media.test/cover.jpg",
        media_urls=[f"https://media.test/{i}.jpg" for i in range(5)] if platform == XHS else [],
    )


class Catalog(MockPlatformAdapter):
    def __init__(self, platform, config):
        super().__init__(platform, config)
        self.search = []
        self.detail = {}
        self.profiles = {}
        self.error = None

    async def search_contents(self, keyword, max_pages=None):
        self.calls.append(("search", keyword, max_pages))
        if self.error:
            raise self.error
        return self.search

    async def fetch_creator_posts(self, creator_uid, limit=10):
        self.calls.append(("creator", creator_uid, limit))
        return self.profiles.get(
            creator_uid,
            [post(self.platform, str(i), uid=creator_uid, likes=500) for i in range(limit)],
        )

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        self.calls.append(("detail", content_id))
        return self.detail[content_id]


@pytest.fixture
def offline_settings(migrated):
    return migrated.model_copy(
        update={
            "auto_seed_demo": False,
            "pipeline_mock_mode": True,
            "scheduler_enabled": False,
            "openai_api_key": "",
            "tikhub_api_key": "",
            "hermes_enabled": False,
        }
    )


@pytest.fixture
async def radar(offline_settings):
    app = create_app(offline_settings)
    async with app.router.lifespan_context(app):
        async with app.state.session_factory.begin() as db:
            for niche in await db.scalars(select(Niche)):
                niche.platform_keywords = (
                    {p.value: ["用品"] for p in Platform} if niche.slug == "pet_non_food" else {}
                )
        yield app


@pytest.fixture
def registry(offline_settings):
    config = offline_settings.to_engine_config()
    adapters = AdapterRegistry(config, mock=True)
    adapters.adapters = {p: Catalog(p, config) for p in Platform}
    return adapters


@pytest.fixture
def run(radar, registry):
    return partial(
        run_half_day_batch, radar.state.session_factory, radar.state.settings, registry=registry
    )


@pytest.fixture
async def api(radar):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=radar), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
async def llm(offline_settings):
    config = offline_settings.to_engine_config()
    calls = Counter()

    def completion(request):
        body = json.loads(request.content)
        system, user = body["messages"]
        title = json.loads(user["content"][0]["text"])["title"]
        model = body["model"]
        calls[title, model] += 1
        if model == config.stage1_model:
            assert "冻干" in system["content"] and "pet_non_food" in system["content"]
            if title == "暂时失败" and calls[title, model] == 1:
                return httpx.Response(503)
            allowed = "猫粮" not in title
            result = {
                "is_relevant": allowed,
                "matched_niche_slugs": ["pet_non_food"] if allowed else [],
                "confidence": 0.93,
                "reject_reason": None if allowed else "可食用的冻干猫粮",
            }
        else:
            assert model == config.stage2_model
            result = {
                "ai_product_type": title,
                "ai_selling_points": ["可拆洗", "易收纳"],
                "ai_visual_hook": "展开对比",
                "ai_target_scene": "室内养宠",
                "ai_summary": "展示展开过程",
                "ai_tags": ["测评", "宠物用品"],
            }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(completion)) as client:
        yield AIPipeline(config, client), calls


async def test_two_batches_retrack_baselines_and_distinct_historical_hits(
    radar, registry, run, llm
):
    sessions = radar.state.session_factory
    ai, _ = llm
    adapter = registry.get(XHS)
    old, tracked = post(XHS, "old", age=71), post(XHS, likes=300)
    adapter.search = [old, tracked]
    seed_uid = "000900719925474099355"
    adapter.profiles[seed_uid] = [post(XHS, "seed-post", uid=seed_uid, likes=721)]
    douyin = registry.get(Platform.DOUYIN)
    douyin.search = [post(Platform.DOUYIN)]
    async with sessions.begin() as db:
        pet_id = await db.scalar(select(Niche.id).where(Niche.slug == "pet_non_food"))
        db.add(
            SeedCreator(
                platform=Platform.DOUYIN,
                creator_uid=UID,
                niche_id=pet_id,
                status="paused",
                median_we=2000,
                median_updated_at=NOW - timedelta(days=6, hours=18),
            )
        )
        for niche in await db.scalars(
            select(Niche).where(Niche.slug.in_(["pet_non_food", "aroma"]))
        ):
            db.add(
                SeedCreator(
                    platform=XHS,
                    creator_uid=seed_uid,
                    niche_id=niche.id,
                    status="active",
                    median_we=10,
                    median_updated_at=NOW - timedelta(days=7),
                )
            )

    media = httpx.MockTransport(
        lambda req: httpx.Response(
            200, content=req.url.path.encode(), headers={"Content-Type": "image/jpeg"}
        )
    )
    async with httpx.AsyncClient(transport=media) as client:
        archive = MediaArchiver.from_config(radar.state.settings.to_engine_config(), client)
        first = await run(now=NOW, ai_pipeline=ai, archiver=archive)
    assert first.status == "success" and first.batch_key == "2026-12-09_08"
    assert first.platform_stats[XHS]["fetched"] == 3
    assert adapter.calls.count(("creator", UID, 10)) == 1
    assert ("creator", UID, 10) not in douyin.calls
    async with sessions() as db:
        deltas = (await db.scalars(select(ContentSnapshot.delta_we_12h))).all()
        assert deltas == [0, 0, 0, 0]
        assert (
            await db.scalar(select(SeedCreator.id).where(SeedCreator.status == "candidate")) is None
        )
        row = await db.scalar(
            select(Content).where(Content.platform == XHS, Content.content_id == POST)
        )
        assert (
            await db.scalar(
                select(Content.latest_outlier).where(Content.platform == Platform.DOUYIN)
            )
            == 2
        )
        cover, gallery = row.cover_oss_url, row.media_oss_urls
        assert cover and len(set(gallery)) == 4
        root = radar.state.settings.to_engine_config().media_storage_dir
        assert [(root / url.removeprefix("/media/")).read_bytes() for url in gallery] == [
            f"/{i}.jpg".encode() for i in range(4)
        ]

    # Only the new post qualifies today. The other hit aged out of the 72h board.
    adapter.search = [post(XHS, "new")]
    adapter.detail[POST] = tracked.model_copy(update={"likes": 360})
    adapter.profiles[seed_uid][0].likes += 60
    broken_archive = AsyncMock()
    broken_archive.archive.side_effect = OSError("storage unavailable")
    second = await run(now=NEXT, ai_pipeline=ai, archiver=broken_archive)
    assert second.status == "success" and second.batch_key == "2026-12-09_20"
    assert second.ai_stats["cached"] == 3
    assert [call for call in adapter.calls if call[0] == "detail"] == [("detail", POST)]
    assert adapter.calls.count(("creator", UID, 10)) == 1
    assert adapter.calls.count(("creator", seed_uid, 10)) == 2
    assert douyin.calls.count(("creator", UID, 10)) == 1
    async with sessions() as db:
        candidate = (
            await db.scalars(select(SeedCreator).where(SeedCreator.status == "candidate"))
        ).one()
        assert (candidate.creator_uid, candidate.discovered_from, candidate.median_we) == (
            UID,
            "auto_radar",
            500,
        )
        seeds = (await db.scalars(select(SeedCreator).where(SeedCreator.status == "active"))).all()
        assert all(
            s.median_we == 721 and s.median_updated_at.replace(tzinfo=UTC) == NOW for s in seeds
        )
        refreshed = await db.scalar(select(SeedCreator).where(SeedCreator.status == "paused"))
        assert (
            refreshed.median_we == 500 and refreshed.median_updated_at.replace(tzinfo=UTC) == NEXT
        )
        row = await db.scalar(
            select(Content).where(Content.platform == XHS, Content.content_id == POST)
        )
        assert (row.cover_oss_url, row.media_oss_urls, row.creator_uid) == (cover, gallery, UID)
        assert (row.latest_batch_id, row.latest_we, row.latest_velocity) == (second.id, 360, 5)
        snap = await db.scalar(
            select(ContentSnapshot).where(
                ContentSnapshot.content_pk_id == row.id, ContentSnapshot.batch_id == second.id
            )
        )
        assert (snap.delta_we_12h, snap.velocity_per_hour, float(snap.outlier_score)) == (
            60,
            5,
            0.72,
        )
        seed_slugs = set(
            await db.scalars(
                select(Niche.slug)
                .join(ContentNiche)
                .join(Content)
                .where(Content.content_id == "seed-post")
            )
        )
        assert seed_slugs == {"aroma", "pet_non_food"}


async def test_isolated_platform_failure_visible_in_health_board_and_digest(
    registry, run, api, llm
):
    ai, _ = llm
    for p in Platform:
        registry.get(p).search = [post(p)]
    registry.get(XHS).error = RuntimeError("provider unavailable")
    batch = await run(now=NOW, ai_pipeline=ai)
    assert batch.status == "partial_failed"
    health = (await api.get(API + "/batches")).json()["items"][0]
    for p, stat in health["platform_stats"].items():
        assert stat["duration_ms"] >= 0 and stat["duration_seconds"] >= 0
        if p == XHS:
            assert (stat["fetched"], stat["api_calls"], stat["status"]) == (0, 1, "failed")
            assert stat["errors"] == ["RuntimeError: provider unavailable"]
        else:
            assert (stat["fetched"], stat["api_calls"], stat["status"], stat["errors"]) == (
                1,
                2,
                "success",
                [],
            )
    board = (await api.get(API + "/contents")).json()
    expected = {p.value for p in Platform if p != XHS}
    assert {card["platform"] for card in board["items"]} == expected
    assert all((card["content_id"], card["creator_uid"]) == (POST, UID) for card in board["items"])
    digest = (await api.get(API + "/digest/latest")).json()
    assert digest["batch_id"] == board["batch_id"] == batch.id
    pet = next(s for s in digest["sections"] if s["niche_slug"] == "pet_non_food")
    assert {card["platform"] for card in pet["top_items"]} == expected
    for p in Platform:
        registry.get(p).error = RuntimeError("unavailable")
    failed = await run(now=NEXT, ai_pipeline=ai, batch_key="provider-outage")
    assert failed.status == "failed" and failed.batch_key == "provider-outage"
    assert all(s["status"] == "failed" for s in failed.platform_stats.values())
    assert (await api.get(API + "/digest/latest")).json()["batch_id"] == batch.id


async def test_ai_cache_pet_food_exclusion_and_failed_retry(radar, registry, run, api, llm):
    ai, calls = llm
    registry.get(XHS).search = [
        post(XHS),
        post(XHS, "food", title="冻干猫粮"),
        post(XHS, "retry", title="暂时失败"),
    ]
    first = await run(now=NOW, ai_pipeline=ai)
    assert first.ai_stats == {
        "cached": 0,
        "funnel_input": 3,
        "analyzed": 3,
        "relevant": 1,
        "irrelevant": 1,
        "failed": 1,
    }
    async with radar.state.session_factory() as db:
        failed = await db.scalar(select(Content).where(Content.content_id == "retry"))
        assert failed.ai_status == "failed" and failed.ai_analyzed_at is None
    second = await run(now=NEXT, ai_pipeline=ai)
    assert second.ai_stats == {
        "cached": 2,
        "funnel_input": 1,
        "analyzed": 1,
        "relevant": 1,
        "irrelevant": 0,
        "failed": 0,
    }
    assert calls == Counter(
        {
            ("猫爬架", ai.config.stage1_model): 1,
            ("猫爬架", ai.config.stage2_model): 1,
            ("冻干猫粮", ai.config.stage1_model): 1,
            ("暂时失败", ai.config.stage1_model): 2,
            ("暂时失败", ai.config.stage2_model): 1,
        }
    )
    board = (await api.get(API + "/contents")).json()
    assert {card["content_id"] for card in board["items"]} == {POST, "retry"}
    card = next(c for c in board["items"] if c["content_id"] == POST)
    detail = (await api.get(f"{API}/contents/{card['id']}")).json()
    assert detail["ai_status"] == "relevant" and detail["ai_analyzed_at"]
    assert detail["ai_product_type"] == "猫爬架" and detail["ai_reject_reason"] is None
    assert (
        detail["ai_selling_points"] == ["可拆洗", "易收纳"]
        and detail["ai_visual_hook"] == "展开对比"
    )
    assert detail["ai_target_scene"] == "室内养宠" and detail["ai_summary"] == "展示展开过程"
    assert detail["ai_tags"] == ["测评", "宠物用品"]
    async with radar.state.session_factory() as db:
        food = await db.scalar(select(Content).where(Content.content_id == "food"))
        assert (
            food.ai_status == "irrelevant"
            and food.ai_analyzed_at
            and "猫粮" in food.ai_reject_reason
        )
        link = await db.scalar(select(ContentNiche).where(ContentNiche.content_pk_id == card["id"]))
        assert link.match_source == "ai_reclassified" and float(link.confidence) == 0.93


async def test_authenticated_manual_trigger_runs_default_offline_pipeline(radar, api):
    token = (
        await api.post(API + "/auth/login", json={"username": "ops1", "password": "ops123"})
    ).json()["access_token"]
    assert (await api.post(API + "/batches/trigger")).status_code == 401
    response = await api.post(
        API + "/batches/trigger", headers={"Authorization": "Bearer " + token}
    )
    assert response.status_code == 202
    batch = (await api.get(API + "/batches")).json()["items"][0]
    assert batch["id"] == response.json()["batch_id"] and batch["status"] == "success"
    assert batch["finished_at"] and batch["ai_stats"]["skipped_no_api_key"] is True
    assert batch["ai_stats"]["funnel_input"] == 8 and batch["ai_stats"]["cached"] == 0
    # No LLM credential: the collected, pending cards are accessible through the audit filter.
    cards = (
        await api.get(
            API + "/contents",
            params={"team_status": "new", "ai_status": "all", "batch_id": batch["id"]},
        )
    ).json()
    assert cards["total"] == 8 and {c["platform"] for c in cards["items"]} == set(Platform)


async def test_scheduler_cron_and_lifespan_shutdown(offline_settings):
    for enabled in (False, True):
        app = create_app(offline_settings.model_copy(update={"scheduler_enabled": enabled}))
        async with app.router.lifespan_context(app):
            scheduler = app.state.scheduler
            if not enabled:
                assert scheduler is None
                continue
            assert scheduler.running
            job = scheduler.get_job("half_day_trend_radar")
            zone = ZoneInfo(offline_settings.scheduler_timezone)
            first = job.trigger.get_next_fire_time(None, NOW.astimezone(zone))
            assert first == NOW and first.hour == 8
            second = job.trigger.get_next_fire_time(first, first + timedelta(seconds=1))
            assert second == NEXT and second.hour == 20
            app.state.pipeline_runner = AsyncMock()
            await job.func()
            app.state.pipeline_runner.assert_awaited_once_with(
                app.state.session_factory, app.state.settings
            )
    assert not scheduler.running


async def test_hermes_disabled_delivery_failure_retry_and_idempotence(
    radar, registry, run, llm, respx_mock
):
    ai, _ = llm
    registry.get(XHS).search = [post(XHS, str(i), likes=4000 + i) for i in range(5)]
    sender = AsyncMock(return_value=True)
    batch = await run(now=NOW, ai_pipeline=ai, hermes_sender=sender)
    assert batch.digest_sent_at is None
    sender.assert_not_awaited()

    settings = radar.state.settings
    settings.hermes_enabled = True
    settings.hermes_mode = "webhook"
    settings.hermes_webhook_url = "https://hermes.test/report"
    settings.hermes_webhook_secret = "test-only"
    route = respx_mock.post(settings.hermes_webhook_url).mock(
        side_effect=[httpx.Response(503), httpx.Response(204)]
    )
    retry = partial(run, batch_id=batch.id, now=NOW, ai_pipeline=ai)
    failed = await retry()
    assert failed.status == "success" and failed.digest_sent_at is None
    delivered = await retry()
    assert delivered.digest_sent_at is not None
    again = await retry()
    assert again.digest_sent_at == delivered.digest_sent_at and route.call_count == 2
    payload = json.loads(route.calls.last.request.content)
    assert payload["batch_id"] == batch.id and "半日热点战报" in payload["markdown_preview"]
    top = next(s["top_items"] for s in payload["sections"] if s["niche_slug"] == "pet_non_food")
    assert [item["content_id"] for item in top] == ["4", "3", "2"]
    assert {item["creator_uid"] for item in top} == {UID}
    async with radar.state.session_factory() as db:
        assert (await db.get(CrawlBatch, batch.id)).digest_sent_at == delivered.digest_sent_at
        assert await db.scalar(select(func.count()).select_from(ContentSnapshot)) == 5

    other = await run(now=NOW, ai_pipeline=ai, hermes_sender=sender)
    assert other.digest_sent_at and other.batch_key != batch.batch_key
    sender.assert_awaited_once()
    assert sender.await_args.args[0].batch_id == other.id
