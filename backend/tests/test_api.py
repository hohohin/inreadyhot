import itertools
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from sqlalchemy import delete, select, update

from app.db.models import Content, ContentNiche, ContentSnapshot, CrawlBatch, Niche, TeamAnnotation
from app.main import create_app

API = "/api/v1"
CONTENTS = API + "/contents"
EMPTY = "本半日该领域无明显起量内容"
CARD_FIELDS = {
    "id",
    "platform",
    "content_id",
    "content_type",
    "creator_uid",
    "creator_nickname",
    "source_type",
    "title",
    "published_at",
    "origin_url",
    "cover_oss_url",
    "media_count",
    "niche_slugs",
    "ai_status",
    "ai_product_type",
    "ai_selling_points",
    "ai_summary",
    "ai_tags",
    "latest_we",
    "latest_delta_we_12h",
    "latest_velocity",
    "latest_norm_score",
    "latest_outlier",
    "latest_plays",
    "annotation",
}


async def get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_health_login_and_bearer(async_client, login, settings):
    assert await get(async_client, "/health") == {"status": "ok"}
    me = API + "/auth/me"
    bad = await async_client.post(
        API + "/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert bad.status_code == 401
    assert (await async_client.get(me)).status_code == 401
    expired = jwt.encode(
        {"sub": "admin", "exp": datetime.now(UTC) - timedelta(seconds=1)},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    for token in ("invalid", expired):
        assert (
            await async_client.get(me, headers={"Authorization": f"Bearer {token}"})
        ).status_code == 401
    for name, password, display, role in [
        ("admin", "admin123", "管理员", "admin"),
        ("ops1", "ops123", "选品运营A", "member"),
        ("ops2", "ops123", "内容运营B", "member"),
    ]:
        result = await async_client.post(
            API + "/auth/login", json={"username": name, "password": password}
        )
        body = result.json()
        assert result.status_code == 200 and body["token_type"] == "bearer"
        assert body["user"] == {"username": name, "display_name": display, "role": role}
        assert (await async_client.get(me, headers=await login(name, password))).json() == body[
            "user"
        ]


async def test_batches_order_trigger_and_empty_batch(async_client, login, session):
    path = API + "/batches"
    history = await get(async_client, path)
    assert len(history["items"]) == 3 and history["latest_batch_id"] == history["items"][0]["id"]
    assert set(history["items"][0]) == {
        "id",
        "batch_key",
        "scheduled_at",
        "started_at",
        "finished_at",
        "status",
        "platform_stats",
        "ai_stats",
        "digest_sent_at",
    }
    keys = [(b["scheduled_at"], b["id"]) for b in history["items"]]
    assert keys == sorted(keys, reverse=True)
    headers = await login()
    assert (await async_client.post(path + "/trigger")).status_code == 401
    result = await async_client.post(path + "/trigger", headers=headers)
    assert result.status_code == 202
    new = result.json()
    assert new["status"] == "running" and new["batch_id"] != history["latest_batch_id"]
    assert (await get(async_client, CONTENTS)) == {
        "items": [],
        "total": 0,
        "batch_id": new["batch_id"],
        "page": 1,
        "page_size": 24,
        "empty_hint": EMPTY,
    }
    assert (await get(async_client, API + "/digest/latest"))["batch_id"] == history[
        "latest_batch_id"
    ]
    assert (await get(async_client, path, limit=1))["items"][0]["batch_key"] == new["batch_key"]
    # A tie in scheduled_at must prefer the higher database id.
    newest = await session.get(CrawlBatch, new["batch_id"])
    tie = CrawlBatch(batch_key="manual-tie", scheduled_at=newest.scheduled_at)
    session.add(tie)
    await session.commit()
    assert (await get(async_client, path, limit=1))["latest_batch_id"] == tie.id


async def test_board_contract_order_platform_forms_and_pagination(async_client):
    board = await get(async_client, CONTENTS)
    items = board["items"]
    assert board["total"] == len(items) >= 6
    assert board["empty_hint"] is None and board["batch_id"] is not None
    assert all(
        set(c) == CARD_FIELDS and type(c["content_id"]) is type(c["creator_uid"]) is str
        for c in items
    )
    assert (
        next(c for c in items if c["content_id"] == "1928374655647382910")["creator_uid"]
        == "9827364512345678901"
    )
    assert all(c["ai_status"] == "relevant" for c in items)
    assert [c["latest_norm_score"] for c in items] == sorted(
        (c["latest_norm_score"] for c in items), reverse=True
    )
    xhs = (await get(async_client, CONTENTS, platforms="xiaohongshu"))["items"]
    assert len(xhs) == 2 and {c["platform"] for c in xhs} == {"xiaohongshu"}
    assert xhs[0]["latest_velocity"] > xhs[1]["latest_velocity"]
    assert (
        xhs[0]["latest_norm_score"] < xhs[1]["latest_norm_score"]
    )  # Sort keys are distinguishable.
    comma = await get(async_client, CONTENTS, platforms="douyin,xiaohongshu")
    repeated = await async_client.get(
        CONTENTS, params=[("platforms", "douyin"), ("platforms", "xiaohongshu")]
    )
    assert repeated.json() == comma
    assert comma["items"] == [c for c in items if c["platform"] in {"douyin", "xiaohongshu"}]
    page = await get(async_client, CONTENTS, page=2, page_size=2)
    assert page["items"] == items[2:4] and page["total"] == len(items)
    assert page["page"] == page["page_size"] == 2
    for params in ({"page_size": 101}, {"page_size": 0}, {"page": 0}, {"board_type": "other"}):
        assert (await async_client.get(CONTENTS, params=params)).status_code == 422


async def test_board_thresholds_cross_niche_and_snapshot_fallback(async_client, session):
    latest = await session.scalar(select(CrawlBatch).order_by(CrawlBatch.scheduled_at.desc()))
    niches = {n.slug: n for n in (await session.scalars(select(Niche))).all()}
    niches["aroma"].platform_floor_we = {"douyin": 1600}
    niches["jewelry"].platform_floor_we = {"douyin": 1800}
    extras = []
    for i, (we, outlier) in enumerate([(1599, 9), (1600, 2.99), (1600, 3), (1800, 4)]):
        content = Content(
            platform="douyin",
            content_id=f"boundary-{i}",
            creator_uid="00010",
            title="boundary",
            source_type="search",
            published_at=latest.scheduled_at,
            ai_status="relevant",
            latest_batch_id=latest.id,
            latest_we=we,
            latest_velocity=25 + i,
            latest_norm_score=70 + i,
            latest_outlier=outlier,
        )
        session.add(content)
        await session.flush()
        extras.append(content)
        session.add_all(
            [
                ContentNiche(content_pk_id=content.id, niche_id=niches[slug].id)
                for slug in ("aroma", "jewelry")
            ]
        )
    await session.commit()
    board = await get(async_client, CONTENTS, q="boundary", batch_id=latest.id)
    assert [c["content_id"] for c in board["items"]] == ["boundary-3", "boundary-2", "boundary-1"]
    assert board["items"][1]["latest_we"] == 1600 and board["items"][1]["latest_plays"] is None
    outliers = await get(async_client, CONTENTS, board_type="outlier", q="boundary")
    assert [c["latest_outlier"] for c in outliers["items"]] == [4, 3]
    jewelry = await get(async_client, CONTENTS, q="boundary", niche="jewelry")
    assert [c["id"] for c in jewelry["items"]] == [extras[3].id]
    aroma = await get(async_client, CONTENTS, q="boundary", niche="aroma")
    assert aroma == board
    assert (await get(async_client, CONTENTS, batch_id=987654))["empty_hint"] == EMPTY


async def test_historical_snapshots_and_reference_time(async_client, session):
    batches = (await get(async_client, API + "/batches"))["items"]
    old = await session.get(CrawlBatch, batches[-1]["id"])
    old.scheduled_at -= timedelta(days=10)
    c = await session.scalar(select(Content).where(Content.content_id == "1928374655647382910"))
    c.published_at = old.scheduled_at - timedelta(hours=72)
    await session.commit()
    details = await get(async_client, CONTENTS + f"/{c.id}")
    historical = await get(async_client, CONTENTS, batch_id=old.id, q=c.creator_nickname)
    assert historical["batch_id"] == old.id and historical["total"] == 1
    card, point = historical["items"][0], details["snapshots"][0]
    assert point["batch_id"] == old.id
    for card_field, snapshot_field in (
        ("latest_we", "weighted_engagement"),
        ("latest_velocity", "velocity_per_hour"),
        ("latest_norm_score", "norm_velocity_score"),
        ("latest_outlier", "outlier_score"),
        ("latest_delta_we_12h", "delta_we_12h"),
        ("latest_plays", "plays"),
    ):
        assert card[card_field] == point[snapshot_field]
    assert card["latest_we"] < details["latest_we"]
    assert (await get(async_client, CONTENTS, q=c.creator_nickname))["total"] == 0
    c.published_at -= timedelta(seconds=1)
    await session.commit()
    assert (await get(async_client, CONTENTS, batch_id=old.id, q=c.creator_nickname))["total"] == 0


async def test_workspace_skips_age_and_implicit_floor(async_client, session):
    c = await session.scalar(select(Content).where(Content.content_id == "1928374655647382910"))
    c.published_at = datetime.now(UTC) - timedelta(days=20)
    await session.execute(
        update(ContentSnapshot)
        .where(ContentSnapshot.content_pk_id == c.id)
        .values(weighted_engagement=1)
    )
    await session.commit()
    query = {"q": c.creator_nickname, "assignee": "ops1"}
    assert (await get(async_client, CONTENTS, **query))["empty_hint"] == EMPTY
    workspace = await get(async_client, CONTENTS, **query, team_status="reviewing,selected")
    assert workspace["batch_id"] is None and [r["id"] for r in workspace["items"]] == [c.id]
    assert (
        await get(async_client, CONTENTS, **query, team_status="selected", board_type="trending")
    )["total"] == 0
    assert (await get(async_client, CONTENTS, team_status="selected", assignee="unknown"))[
        "total"
    ] == 0


async def test_niche_content_type_search_ai_status(async_client, session):
    for kind in ("video", "image_post"):
        result = await get(async_client, CONTENTS, content_type=kind, platforms="xiaohongshu")
        assert result["total"] == 1 and result["items"][0]["content_type"] == kind
        if kind == "image_post":
            assert result["items"][0]["media_count"] in (3, 4)
            assert set(result["items"][0]["niche_slugs"]) == {"aroma", "jewelry"}
    c = await session.scalar(select(Content).where(Content.content_id == "xhs-note-001"))
    fields = ["title", "body_text", "creator_nickname", "ai_product_type", "ai_summary"]
    for field in fields:
        setattr(c, field, f"test-{field}")
    await session.commit()
    for field in fields:
        result = await get(async_client, CONTENTS, q=f"TEST-{field}", niche="aroma")
        assert [r["id"] for r in result["items"]] == [c.id]
    assert (await get(async_client, CONTENTS, q="TEST-title", niche="pet_non_food"))[
        "empty_hint"
    ] == EMPTY
    hidden = (await get(async_client, CONTENTS, ai_status="irrelevant"))["items"]
    assert len(hidden) == 1 and "猫粮" in hidden[0]["title"]
    assert hidden[0] in (await get(async_client, CONTENTS, ai_status="all"))["items"]


async def test_detail_media_snapshots_annotation(async_client, login, session):
    c = await session.scalar(select(Content).where(Content.content_type == "image_post"))
    path = CONTENTS + f"/{c.id}"
    await session.execute(delete(TeamAnnotation).where(TeamAnnotation.content_pk_id == c.id))
    await session.commit()
    detail = await get(async_client, path)
    assert set(detail) == CARD_FIELDS | {
        "body_text",
        "hashtags",
        "media_oss_urls",
        "asr_transcript",
        "ai_reject_reason",
        "ai_visual_hook",
        "ai_target_scene",
        "ai_analyzed_at",
        "snapshots",
    }
    assert all(
        detail[f]
        for f in (
            "body_text",
            "hashtags",
            "ai_product_type",
            "ai_selling_points",
            "ai_summary",
            "ai_visual_hook",
            "ai_target_scene",
            "ai_analyzed_at",
        )
    )
    assert detail["annotation"] == {
        "status": "new",
        "note": None,
        "assignee": None,
        "updated_at": None,
        "updated_by": None,
    }
    assert detail["media_count"] == len(detail["media_oss_urls"]) >= 3
    for url in set(detail["media_oss_urls"] + [detail["cover_oss_url"]]):
        response = await async_client.get(url)
        assert response.status_code == 200 and response.headers["content-type"].startswith("image/")
    points = detail["snapshots"]
    assert len(points) == 3 and all(p["plays"] is None for p in points)
    fields = "batch_id batch_key captured_at likes comments collects shares plays weighted_engagement delta_we_12h velocity_per_hour norm_velocity_score outlier_score"
    assert set(points[0]) == set(fields.split())
    times = [datetime.fromisoformat(p["captured_at"]) for p in points]
    assert all(b - a == timedelta(hours=12) for a, b in itertools.pairwise(times))
    assert all(t.utcoffset() == timedelta(0) for t in times)
    endpoint = path + "/annotation"
    patch = {"status": "reviewing", "assignee": "ops2", "note": "测试复刻"}
    assert (await async_client.patch(endpoint, json=patch)).status_code == 401
    headers = await login()
    result = await async_client.patch(endpoint, json=patch, headers=headers)
    assert result.status_code == 200
    assert result.json() == {
        **patch,
        "updated_by": "ops1",
        "updated_at": result.json()["updated_at"],
    }
    assert result.json()["updated_at"]
    second = await async_client.patch(
        endpoint, json={"status": "selected", "note": None}, headers=headers
    )
    assert second.json()["assignee"] == "ops2" and second.json()["note"] is None
    assert (await get(async_client, path))["annotation"] == second.json()
    assert (
        await async_client.patch(endpoint, json={"status": "invalid"}, headers=headers)
    ).status_code == 422
    assert (await async_client.get(CONTENTS + "/99999")).status_code == 404
    assert (
        await async_client.patch(CONTENTS + "/99999/annotation", json=patch, headers=headers)
    ).status_code == 404


async def test_creator_workflow_strict_ids_and_conflicts(async_client, login):
    path = API + "/creators"
    assert (await get(async_client, path, status="candidate"))["total"] > 0
    headers = await login()
    payload = {
        "niche_slug": "jewelry",
        "platform": "douyin",
        "creator_uid": "001928374655647382910",
        "status": "candidate",
        "nickname": "测试账号",
        "follower_count": 500,
    }
    assert (await async_client.post(path, json=payload)).status_code == 401
    for invalid in (1928374655647382910, 1.23):
        assert (
            await async_client.post(path, json={**payload, "creator_uid": invalid}, headers=headers)
        ).status_code == 422
    assert (
        await async_client.post(path, json={**payload, "niche_slug": "unknown"}, headers=headers)
    ).status_code == 404
    created = await async_client.post(path, json=payload, headers=headers)
    assert created.status_code == 201
    body = created.json()
    assert body["creator_uid"] == payload["creator_uid"] and body["niche_slug"] == "jewelry"
    assert set(body) == {
        "id",
        "niche_id",
        "niche_slug",
        "platform",
        "creator_uid",
        "nickname",
        "avatar_oss_url",
        "profile_url",
        "follower_count",
        "median_we",
        "median_updated_at",
        "status",
        "discovered_from",
        "created_at",
        "updated_at",
    }
    assert (await async_client.post(path, json=payload, headers=headers)).status_code == 409
    assert (
        await async_client.post(path, json={**payload, "niche_slug": "aroma"}, headers=headers)
    ).status_code == 201
    url = path + f"/{body['id']}"
    filtered = await get(async_client, path, status="candidate", niche="jewelry", platform="douyin")
    assert body in filtered["items"] and filtered["total"] == len(filtered["items"])
    assert (await async_client.post(url + "/approve")).status_code == 401
    assert (await async_client.post(url + "/approve", headers=headers)).json()["status"] == "active"
    changes = {"status": "paused", "nickname": "已更新", "median_we": 2500.5, "follower_count": 700}
    assert (await async_client.patch(url, json=changes)).status_code == 401
    modified = (await async_client.patch(url, json=changes, headers=headers)).json()
    assert all(modified[k] == v for k, v in changes.items()) and modified["median_updated_at"]
    assert (await async_client.post(path + "/99999/approve", headers=headers)).status_code == 404
    assert (
        await async_client.patch(path + "/99999", json=changes, headers=headers)
    ).status_code == 404


async def test_niche_settings_and_digest(async_client, login):
    path = API + "/niches"
    niches = (await get(async_client, path))["items"]
    assert {n["slug"] for n in niches} == {"jewelry", "aroma", "pet_non_food"}
    aroma = next(n for n in niches if n["slug"] == "aroma")
    assert await get(async_client, path + "/aroma") == aroma
    digest = await get(async_client, API + "/digest/latest")
    assert digest["batch_id"] == (await get(async_client, API + "/batches"))["latest_batch_id"]
    assert digest["markdown_preview"] and len(digest["sections"]) == 3
    for section in digest["sections"]:
        slug = section["niche_slug"]
        assert section["niche_name"] in digest["markdown_preview"]
        assert parse_qs(urlsplit(section["dashboard_niche_url"]).query) == {
            "batch_id": [str(digest["batch_id"])],
            "niche": [slug],
        }
        assert (
            section["top_items"]
            == (await get(async_client, CONTENTS, niche=slug, page_size=3))["items"]
        )
        assert 1 <= len(section["top_items"]) <= 3
    headers = await login()
    updates = {
        "is_active": False,
        "positive_rules": "开箱",
        "platform_keywords": {"tiktok": ["candle"]},
        "platform_floor_we": {"tiktok": 5000},
    }
    assert (await async_client.patch(path + "/aroma", json=updates)).status_code == 401
    result = await async_client.patch(path + "/aroma", json=updates, headers=headers)
    assert result.status_code == 200 and all(result.json()[k] == v for k, v in updates.items())
    assert await get(async_client, path + "/aroma") == result.json()
    assert {
        s["niche_slug"] for s in (await get(async_client, API + "/digest/latest"))["sections"]
    } == {"jewelry", "pet_non_food"}
    assert (await async_client.get(path + "/missing")).status_code == 404
    assert (
        await async_client.patch(path + "/missing", json={}, headers=headers)
    ).status_code == 404


async def test_disabled_seed_and_custom_team(migrated):
    settings = migrated.model_copy(
        update={
            "auto_seed_demo": False,
            "team_users_json": '[{"username":"reader","password":"自定义","display_name":"测试","role":"member"}]',
        }
    )
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://empty",
        ) as client,
    ):
        assert await get(client, API + "/batches") == {"items": [], "latest_batch_id": None}
        assert (await get(client, CONTENTS))["batch_id"] is None
        digest = await get(client, API + "/digest/latest")
        assert digest["batch_id"] is None
        assert {s["niche_slug"] for s in digest["sections"]} == {"jewelry", "aroma", "pet_non_food"}
        assert all(s["top_items"] == [] for s in digest["sections"])
        assert (
            await client.post(
                API + "/auth/login", json={"username": "admin", "password": "admin123"}
            )
        ).status_code == 401
        assert (
            await client.post(
                API + "/auth/login", json={"username": "reader", "password": "自定义"}
            )
        ).status_code == 200


async def test_unbatched_board_uses_current_time_and_default_floor(async_client, session):
    await session.execute(delete(Content))
    await session.execute(delete(CrawlBatch))
    now = datetime.now(UTC)
    for key, age, we in [("at-floor", 71, 400), ("below-floor", 71, 399), ("old", 73, 800)]:
        session.add(
            Content(
                platform="xiaohongshu",
                content_id=key,
                creator_uid="00001",
                source_type="search",
                published_at=now - timedelta(hours=age),
                latest_we=we,
                ai_status="relevant",
            )
        )
    await session.commit()
    board = await get(async_client, CONTENTS)
    assert board["batch_id"] is None
    assert [c["content_id"] for c in board["items"]] == ["at-floor"]
    assert board["items"][0]["niche_slugs"] == []
    workspace = await get(async_client, CONTENTS, team_status="new")
    assert {c["content_id"] for c in workspace["items"]} == {"at-floor", "below-floor", "old"}
