import asyncio
import hashlib
import json
from datetime import date, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.adapters import (
    AdapterRegistry,
    ApiCallBudget,
    BudgetExhaustedError,
    DouyinAdapter,
    LocalStorageBackend,
    MediaArchiver,
    MockPlatformAdapter,
    OSSStorageBackend,
    R2StorageBackend,
    TikTokAdapter,
    WechatChannelsAdapter,
    XiaohongshuAdapter,
    create_adapter,
    run_isolated_tasks,
)
from app.engine import (
    ContentType,
    CreatorPostSummary,
    DigestItem,
    EngineConfig,
    NormalizedContent,
    Platform,
    ScoredItem,
    SnapshotInput,
    SourceType,
)

BIG = 1928374655647382910
API = "https://tikhub.test/api/v1"
CFG = EngineConfig(tikhub_base_url="https://tikhub.test", tikhub_api_key="test-key")
WX = "v2_abcd@finder"


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(timeout=0.2, trust_env=False) as http:
        yield http


def envelope(data):
    return httpx.Response(200, json={"code": 200, "data": data})


def body(call):
    return json.loads(call.request.content)


def aweme(post_id=BIG):
    return {
        "aweme_id": post_id,
        "desc": "珍珠项链",
        "share_url": "https://post.test/s",
        "author": {
            "sec_uid": BIG + 10,
            "nickname": "设计师",
            "avatar_thumb": {"url_list": ["avatar"]},
        },
        "video": {
            "cover": {"url_list": ["cover"]},
            "play_addr": {"url_list": ["video"]},
        },
        "create_time": 1796774400,
        "cha_list": [{"cha_name": "首饰"}],
        "statistics": {
            "digg_count": 17,
            "comment_count": 2,
            "collect_count": 3,
            "share_count": 5,
            "play_count": 98765,
        },
    }


@pytest.mark.parametrize(
    "model",
    [NormalizedContent, CreatorPostSummary, SnapshotInput, ScoredItem, DigestItem],
)
@pytest.mark.parametrize("field", ["content_id", "creator_uid"])
def test_lossless_identifiers(model, field):
    data = {
        "platform": "douyin",
        "creator_uid": BIG + 1,
        "content_id": BIG,
        "content_type": "video",
        "title": None,
        "weighted_engagement": 0,
        "delta_we_12h": 0,
        "velocity_per_hour": 0,
        "outlier_score": 0,
        "latest_delta_we_12h": 0,
        "latest_outlier": 0,
        "trending_eligible": False,
        "outlier_eligible": False,
        "captured_at": "2026-12-09T08:00:00+08:00",
        "published_at": None,
        "ai_status": "pending",
        "source_type": "seed",
    }
    data["title"] = "测试"
    obj = model(**data)
    assert json.loads(obj.model_dump_json())[field] == str(data[field])
    for invalid in (float(BIG), True, False, "", "  ", None):
        with pytest.raises(ValidationError):
            model(**{**data, field: invalid})
        with pytest.raises(ValidationError):
            setattr(obj, field, invalid)
    setattr(obj, field, "00001928374655647382910")
    assert getattr(obj, field) == "00001928374655647382910"
    # Even trusted Pydantic copies must not emit a JSON number on the wire.
    copied = obj.model_copy(update={field: BIG})
    assert json.loads(copied.model_dump_json())[field] == str(BIG)
    with pytest.raises(PydanticSerializationError):
        obj.model_copy(update={field: float(BIG)}).model_dump_json()


def test_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DAILY_TIKHUB_CALL_CAP", "17")
    monkeypatch.setenv("PLATFORM_TIMEOUTS", '{"douyin": 3.25}')
    monkeypatch.setenv("PLATFORM_FLOOR_WE", '{"tiktok": 900}')
    monkeypatch.setenv("ASR_ENABLED", "true")
    monkeypatch.setenv("TIKTOK_PROVIDER", "apify")
    monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("APIFY_API_TOKEN", "alias")
    monkeypatch.setenv("APIFY_TOKEN", "canonical")
    cfg = EngineConfig.from_env()
    assert (cfg.daily_tikhub_call_cap, cfg.asr_enabled, cfg.tiktok_provider) == (
        17,
        True,
        "apify",
    )
    assert cfg.apify_token == "canonical" and cfg.media_storage_dir == tmp_path
    assert cfg.platform_timeouts["douyin"] == 3.25
    assert (
        cfg.platform_floor_we["tiktok"] == 900
        and cfg.platform_floor_we["xiaohongshu"] == 400
    )
    assert EngineConfig().hermes_enabled is False


@pytest.mark.asyncio
async def test_douyin_home_baseline_detail_search_and_billboard(client, respx_mock):
    app = API + "/douyin/app/v3/"
    home = respx_mock.get(app + "fetch_user_post_videos").mock(
        return_value=envelope({"aweme_list": [aweme()]})
    )
    detail = respx_mock.get(app + "fetch_one_video").mock(
        return_value=envelope({"aweme_detail": aweme()})
    )
    search = respx_mock.post(API + "/douyin/search/fetch_video_search_v2").mock(
        side_effect=[
            envelope(
                {
                    "business_data": [{"data": {"aweme_info": aweme(BIG + i)}}],
                    "cursor": i + 10,
                    "has_more": 1,
                    "search_id": "s",
                    "backtrace": "b",
                }
            )
            for i in (0, 1)
        ]
    )
    respx_mock.post(API + "/douyin/billboard/fetch_hot_total_video_list").mock(
        return_value=envelope(
            {
                "data": {
                    "list": [
                        {"itemId": BIG},
                        {"itemId": BIG},
                        {"aweme_info": aweme(BIG + 1)},
                    ]
                }
            }
        )
    )
    adapter = DouyinAdapter(CFG, client=client)
    (summary,) = await adapter.fetch_creator_recent_for_baseline(BIG + 10)
    assert summary.weighted_engagement == 63 and summary.creator_uid == str(BIG + 10)
    assert home.calls[0].request.url.params["sec_user_id"] == str(BIG + 10)
    assert not detail.called
    rows = await adapter.search_contents("项链", 999)
    assert [row.content_id for row in rows] == [str(BIG), str(BIG + 1)]
    assert all(row.plays is None and row.hashtags == ["首饰"] for row in rows)
    assert [body(call)["cursor"] for call in search.calls] == [0, 10]
    assert (
        body(search.calls[1])["search_id"] == "s"
        and body(search.calls[1])["backtrace"] == "b"
    )
    board = await adapter.fetch_billboard("珍珠")
    assert len(board) == 2 and all(
        row.source_type == SourceType.BILLBOARD for row in board
    )
    assert detail.call_count == 1
    assert home.calls[0].request.headers["authorization"] == "Bearer test-key"


@pytest.mark.asyncio
async def test_invalid_wire_id_is_rejected_before_rounding(client, respx_mock):
    broken = aweme()
    broken["author"]["sec_uid"] = False
    respx_mock.get(API + "/douyin/app/v3/fetch_one_video").mock(
        return_value=envelope({"aweme_detail": broken})
    )
    adapter = DouyinAdapter(CFG, client=client)
    with pytest.raises(ValidationError):
        await adapter.fetch_content_detail(BIG)
    with pytest.raises(ValueError):
        await adapter.fetch_content_detail(float(BIG))
    assert len(respx_mock.calls) == 1


def note(i, kind):
    return {
        "id": BIG + i,
        "type": kind,
        "title": "猫爬架",
        "desc": "逐层展示\n包含安装和清洁细节。",
        "user": {"userid": BIG + 100, "nickname": "小红"},
        "cover": {"url": "cover"},
        "image_list": [{"url_size_large": f"img{j}"} for j in range(6)],
        "liked_count": 10,
        "collected_count": 99,
        "comments_count": 3,
        "share_count": 4,
        "time": 1796774400,
    }


@pytest.mark.asyncio
async def test_xhs_sessions_sort_rotation_and_shapes(client, respx_mock):
    api = API + "/xiaohongshu/app_v2/"
    route = respx_mock.get(api + "search_notes").mock(
        side_effect=[
            envelope(
                {
                    "data": {
                        "items": [{"note": note(0, "normal")}],
                        "search_id": "a",
                        "search_session_id": "s",
                    }
                }
            ),
            envelope(
                {
                    "data": {
                        "items": [{"note": note(1, "video")}],
                        "search_id": "b",
                        "search_session_id": "z",
                    }
                }
            ),
            envelope({"data": {"items": [], "search_id": "a"}}),
        ]
    )
    adapter = XiaohongshuAdapter(CFG, client=client)
    photo, video = await adapter.search_contents("猫爬架", 8)
    assert (photo.content_type, video.content_type) == (
        ContentType.IMAGE_POST,
        ContentType.VIDEO,
    )
    assert photo.media_urls == ["img0", "img1", "img2", "img3"] and not video.media_urls
    assert photo.body_text == note(0, "normal")["desc"] and photo.collects == 99
    assert await adapter.search_contents("猫玩具") == []
    requests = [call.request.url.params for call in route.calls]
    assert [q["page"] for q in requests] == ["1", "2", "1"]
    assert [q["sort_type"] for q in requests] == ["popularity_descending"] * 2 + [
        "collect_descending"
    ]
    assert all(
        (q["note_type"], q["time_filter"]) == ("不限", "一天内") for q in requests
    )
    assert "search_id" not in requests[0] and "search_session_id" not in requests[2]
    assert (requests[1]["search_id"], requests[1]["search_session_id"]) == ("a", "s")
    respx_mock.get(api + "get_user_posted_notes").mock(
        return_value=envelope({"data": {"notes": [note(0, "normal")]}})
    )
    respx_mock.get(api + "get_image_note_detail").mock(
        return_value=envelope({"data": [{"note_list": [note(1, "video")]}]})
    )
    (seed,) = await adapter.fetch_creator_posts(BIG + 100)
    assert seed.source_type == SourceType.SEED
    assert (
        await adapter.fetch_content_detail(BIG + 1)
    ).content_type == ContentType.VIDEO


@pytest.mark.asyncio
async def test_wechat_two_stage_filter_dedupe_timeout_and_no_stream(client, respx_mock):
    search = respx_mock.post(API + "/wechat_search/v2/fetch_search").mock(
        side_effect=[
            envelope(
                {
                    "items": [
                        {"title": "猫<em>爬架</em>", "exportId": "export/a"},
                        {"title": "猫粮", "exportId": "export/food"},
                    ],
                    "cursor": "abc+/=",
                }
            ),
            envelope(
                {
                    "items": [
                        {"title": "猫爬架", "exportId": "export/a"},
                        {"title": "猫爬架 2", "exportId": "export/b"},
                    ],
                    "cursor": "next",
                }
            ),
        ]
    )
    row = {
        "id": BIG,
        "username": WX,
        "title": "猫爬架",
        "like_count": 11,
        "comment_count": 12,
        "forward_count": 13,
        "media": {
            "thumb_url": "https://cdn.test/cover",
            "full_url": "https://cdn.test/stream",
            "decode_key": "opaque",
        },
    }
    detail = respx_mock.post(API + "/wechat_channels/v2/fetch_video_detail").mock(
        side_effect=[
            envelope(row),
            envelope({**row, "id": BIG + 1, "fav_count": 0}),
            envelope(row),
        ]
    )
    home = respx_mock.post(API + "/wechat_channels/v2/fetch_user_videos").mock(
        return_value=envelope({"videos": [row]})
    )
    config = EngineConfig(
        tikhub_base_url=CFG.tikhub_base_url, platform_timeouts={"wechat_channels": 1}
    )
    adapter = WechatChannelsAdapter(config, client=client)
    a, b = await adapter.search_contents("猫爬架", 9)
    assert (a.likes, a.comments, a.collects, a.shares, b.collects) == (
        11,
        12,
        None,
        13,
        0,
    )
    assert a.content_id == str(BIG) and a.cover_url.endswith("/cover")
    assert not a.media_urls and "opaque" not in a.model_dump_json()
    assert [body(call)["export_id"] for call in detail.calls] == [
        "export/a",
        "export/b",
    ]
    assert body(search.calls[0]) == {
        "business_type": "video",
        "keyword": "猫爬架",
        "publish_time": "day",
        "sort": "hot",
        "raw": False,
    }
    assert body(search.calls[1])["cursor"] == "abc+/="
    assert (await adapter.fetch_content_detail(BIG)).creator_uid == WX
    (seed,) = await adapter.fetch_creator_posts(WX)
    assert seed.source_type == SourceType.SEED and body(home.calls[0])["username"] == WX
    assert body(detail.calls[2])["object_id"] == str(BIG)
    for call in respx_mock.calls:
        assert min(call.request.extensions["timeout"].values()) >= 30


@pytest.mark.asyncio
async def test_tiktok_hot_switch_and_apify_quota(client, respx_mock):
    config = CFG.model_copy(update={"apify_token": "actor-token"})
    budget = ApiCallBudget(4)
    adapter = TikTokAdapter(config, client=client, budget=budget)
    api = API + "/tiktok/app/v3/"
    search = respx_mock.get(api + "fetch_video_search_result").mock(
        side_effect=[
            envelope(
                {
                    "data": [{"aweme_info": aweme(BIG + i)}],
                    "has_more": 1,
                    "cursor": i + 10,
                }
            )
            for i in range(2)
        ]
    )
    respx_mock.get(api + "fetch_user_post_videos").mock(
        return_value=envelope({"aweme_list": [aweme()]})
    )
    respx_mock.get(api + "fetch_one_video").mock(
        return_value=envelope({"aweme_list": [aweme()]})
    )
    a, b = await adapter.search_contents("candle", 4)
    assert a.plays == 98765 and b.content_id == str(BIG + 1)
    assert [c.request.url.params["offset"] for c in search.calls] == ["0", "10"]
    assert (await adapter.fetch_content_detail(BIG)).plays == 98765
    assert len(await adapter.fetch_creator_posts("MS4sec")) == 1
    config.tiktok_provider = "apify"
    result = {
        "id": BIG,
        "authorMeta": {"id": BIG + 10},
        "playCount": 9001,
        "webVideoUrl": "https://post.test/s",
    }
    actor = respx_mock.post(
        "https://api.apify.com/v2/acts/clockworks~tiktok-scraper/run-sync-get-dataset-items"
    ).mock(return_value=httpx.Response(200, json=[result]))
    search_actor = respx_mock.post(
        "https://api.apify.com/v2/acts/epctex~tiktok-search-scraper/run-sync-get-dataset-items"
    ).mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": BIG,
                    "authorId": BIG + 10,
                    "desc": "#candle",
                    "stats": {"playCount": 9001},
                    "video": {"cover": "https://img.test/cover"},
                    "createTime": 1796774400,
                }
            ],
        )
    )
    (found,) = await adapter.search_contents("candles", 30)
    assert (found.content_id, found.creator_uid, found.plays, found.hashtags) == (
        str(BIG),
        str(BIG + 10),
        9001,
        ["candle"],
    )
    assert body(search_actor.calls[0]) == {
        "search": ["candles"],
        "endPage": 2,
        "maxItems": 20,
        "dateRange": "YESTERDAY",
        "sortType": "MOST_LIKED",
    }
    await adapter.search_contents("candles", 1)
    assert body(search_actor.calls[1])["endPage"] == 1
    assert (await adapter.fetch_creator_recent_for_baseline(BIG + 10))[
        0
    ].creator_uid == str(BIG + 10)
    assert (await adapter.fetch_content_detail(BIG)).content_id == str(BIG)
    assert [body(call)["resultsPerPage"] for call in actor.calls] == [10, 1]
    assert body(actor.calls[0])["profiles"] == [str(BIG + 10)]
    assert str(BIG) in body(actor.calls[1])["postURLs"][0]
    assert all(
        call.request.headers["authorization"] == "Bearer actor-token"
        for call in actor.calls
    )
    assert budget.calls == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [httpx.ReadTimeout("timeout"), httpx.ConnectError("network"), 429, 503]
)
async def test_retry_backoff_and_attempt_accounting(
    failure, client, respx_mock, monkeypatch
):
    sleep = AsyncMock()
    monkeypatch.setattr("app.adapters.base.asyncio.sleep", sleep)
    err = httpx.Response(failure) if isinstance(failure, int) else failure
    route = respx_mock.get(API + "/douyin/app/v3/fetch_one_video").mock(
        side_effect=[err, err, envelope({"aweme_detail": aweme()})]
    )
    budget = ApiCallBudget(3)
    adapter = DouyinAdapter(CFG, client=client, budget=budget, backoff_base=0.125)
    assert (await adapter.fetch_content_detail(BIG)).content_id == str(BIG)
    assert [call.args[0] for call in sleep.await_args_list] == [0.125, 0.25]
    with pytest.raises(BudgetExhaustedError):
        await adapter.fetch_content_detail(BIG)
    assert route.call_count == budget.calls == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "attempts"), [(500, 3), (404, 1)])
async def test_retry_ceiling_and_platform_isolation(
    status, attempts, client, respx_mock, caplog
):
    route = respx_mock.get(API + "/douyin/app/v3/fetch_one_video").mock(
        return_value=httpx.Response(status)
    )
    bad = DouyinAdapter(CFG, client=client, backoff_base=0)
    ok = MockPlatformAdapter("tiktok")
    successes, errors = await run_isolated_tasks(
        {"bad": bad.fetch_content_detail(BIG), "ok": ok.fetch_content_detail(BIG)}
    )
    assert successes["ok"].plays and isinstance(errors["bad"], httpx.HTTPStatusError)
    assert route.call_count == attempts and "bad" in caplog.text


def test_quota_rollover_and_zero_pages():
    day = date(2026, 12, 9)
    budget = ApiCallBudget(1, today=lambda: day)
    budget.consume()
    with pytest.raises(BudgetExhaustedError):
        budget.consume()
    day += timedelta(days=1)
    assert budget.calls == 0
    budget.consume()
    assert budget.search_pages(0, 2) == budget.search_pages(2, 0) == 0
    assert budget.search_pages(10, 4) == 2


@pytest.mark.asyncio
async def test_registry_shares_account_budget_and_preserves_injected_client(
    client, respx_mock
):
    cfg = EngineConfig(
        tikhub_base_url=CFG.tikhub_base_url,
        tikhub_api_key="shared-budget",
        daily_tikhub_call_cap=1,
    )
    respx_mock.get(API + "/douyin/app/v3/fetch_one_video").mock(
        return_value=envelope({"aweme_detail": aweme()})
    )
    async with AdapterRegistry(cfg, client=client) as registry:
        await registry.get("douyin").fetch_content_detail(BIG)
        with pytest.raises(BudgetExhaustedError):
            await registry.get("wechat_channels").fetch_content_detail(BIG)
        with pytest.raises(BudgetExhaustedError):
            await create_adapter("tiktok", cfg, client=client).fetch_content_detail(BIG)
    assert not client.is_closed


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", list(Platform))
async def test_offline_registry(platform):
    async with AdapterRegistry(CFG, mock=True) as registry:
        adapter = registry.get(platform)
        a, b = await adapter.search_contents("香薰", 100)
        assert a.content_id == str(BIG) and b.content_id == str(BIG + 1)
        assert (await adapter.fetch_content_detail(b.content_id)) == b
        assert (
            len(await adapter.fetch_creator_recent_for_baseline(a.creator_uid, 10))
            == 10
        )
        if platform == Platform.WECHAT_CHANNELS:
            assert a.creator_uid.endswith("@finder") and a.creator_uid.startswith("v2_")
            assert [
                key for action, key in adapter.calls if action == "export_detail"
            ] == [f"export/{BIG}", f"export/{BIG + 1}"]
        if platform == Platform.XIAOHONGSHU:
            assert (a.content_type, b.content_type) == (
                ContentType.IMAGE_POST,
                ContentType.VIDEO,
            )
        assert (a.plays is not None) == (platform == Platform.TIKTOK)


@pytest.mark.asyncio
async def test_media_hash_order_partial_failures_and_scope(
    tmp_path, client, respx_mock
):
    storage = LocalStorageBackend(tmp_path)
    archiver = MediaArchiver(storage, client)
    urls = [f"https://img.test/{i}" for i in range(5)]

    def respond(request):
        i = int(request.url.path[1:])
        if i == 1:
            return httpx.Response(403)
        return httpx.Response(
            200,
            content=bytes([i]),
            headers={"Content-Type": "image/png; charset=binary"},
        )

    route = respx_mock.get(url__startswith="https://img.test/").mock(
        side_effect=respond
    )
    item = NormalizedContent(
        platform="xiaohongshu",
        content_type="image_post",
        creator_uid=BIG,
        content_id=BIG,
        cover_url=urls[0],
        media_urls=urls,
        title="整条保留",
    )
    archived = await archiver.archive(item)
    expected = [
        f"/media/{hashlib.sha256(bytes([i])).hexdigest()}.png" for i in (0, 2, 3)
    ]
    assert archived.media_oss_urls == expected and archived.cover_oss_url == expected[0]
    assert archived.title == "整条保留" and item.cover_oss_url is None
    assert [
        p.read_bytes() for p in [tmp_path / name.split("/")[-1] for name in expected]
    ] == [b"\0", b"\2", b"\3"]
    assert route.call_count == 4
    for platform in Platform:
        video = item.model_copy(
            update={"platform": platform, "content_type": ContentType.VIDEO}
        )
        result = await archiver.archive(video)
        assert result.media_oss_urls == [] and result.cover_oss_url == expected[0]
    assert route.call_count == 8
    with pytest.raises(ValueError):
        await storage.save("../escaped-file", b"bad")
    await asyncio.gather(*(storage.save("same.jpg", b"identical") for _ in range(8)))
    assert (tmp_path / "same.jpg").read_bytes() == b"identical"


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", [OSSStorageBackend, R2StorageBackend])
async def test_remote_storage_contract(backend):
    upload = AsyncMock(return_value="https://bucket.test/pic")
    assert (
        await backend(upload).save("pic", b"image", "image/png")
        == "https://bucket.test/pic"
    )
    upload.assert_awaited_once_with("pic", b"image", "image/png")


@pytest.mark.asyncio
async def test_xhs_short_search_card_fetches_full_flat_note_once(client, respx_mock):
    cfg = EngineConfig(tikhub_base_url=CFG.tikhub_base_url)
    api = API + "/xiaohongshu/app_v2/"
    card = {"id": str(BIG), "title": "香薰", "desc": "部分…", "desc_truncated": True}
    respx_mock.get(api + "search_notes").mock(
        return_value=envelope({"items": [{"note": card}, {"note": card}]})
    )
    detail = respx_mock.get(api + "get_image_note_detail").mock(
        return_value=envelope(
            {
                "note_id": str(BIG),
                "user": {"user_id": str(BIG + 1)},
                "title": "香薰",
                "desc": "完整开箱和摆放步骤",
                "image_list": [{"url": "https://cdn.test/pic.jpg"}],
                "interact_info": {"liked_count": 10, "collected_count": 79},
            }
        )
    )
    (found,) = await XiaohongshuAdapter(cfg, client=client).search_contents("香薰")
    assert detail.call_count == 1
    assert (found.body_text, found.collects, found.content_id) == (
        "完整开箱和摆放步骤",
        79,
        str(BIG),
    )


@pytest.mark.asyncio
async def test_changed_quota_counts_prior_calls_and_applies_to_injected_budgets(
    client, respx_mock
):
    cfg = EngineConfig(
        tikhub_base_url=CFG.tikhub_base_url,
        tikhub_api_key="quota-change",
        daily_tikhub_call_cap=3,
    )
    route = respx_mock.get(API + "/douyin/app/v3/fetch_one_video").mock(
        return_value=envelope({"aweme_detail": aweme()})
    )
    await DouyinAdapter(cfg, client=client).fetch_content_detail(BIG)
    cfg.daily_tikhub_call_cap = 1
    with pytest.raises(BudgetExhaustedError):
        await DouyinAdapter(cfg, client=client).fetch_content_detail(BIG)
    cfg.daily_tikhub_call_cap = 0
    with pytest.raises(BudgetExhaustedError):
        await DouyinAdapter(
            cfg, client=client, budget=ApiCallBudget(100)
        ).fetch_content_detail(BIG)
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_media_retry_only_fetches_failed_image(tmp_path, client, respx_mock):
    archiver = MediaArchiver.from_config(
        EngineConfig(media_storage_dir=tmp_path), client
    )
    urls = ["https://cdn.test/cover", "https://cdn.test/body"]
    response = httpx.Response(
        200, content=b"picture", headers={"content-type": "image/jpeg"}
    )
    cover = respx_mock.get(urls[0]).mock(return_value=response)
    body_image = respx_mock.get(urls[1]).mock(
        side_effect=[httpx.Response(404), response]
    )
    item = NormalizedContent(
        platform="xiaohongshu",
        creator_uid=BIG,
        content_id=BIG,
        content_type="image_post",
        cover_url=urls[0],
        media_urls=urls,
    )
    partial = await archiver.archive(item)
    recovered = await archiver.archive(partial)
    assert len(partial.media_oss_urls) == 1 and len(recovered.media_oss_urls) == 2
    assert (cover.call_count, body_image.call_count) == (1, 2)
    assert recovered.cover_oss_url == partial.cover_oss_url


@pytest.mark.asyncio
async def test_lazy_medians_one_home_request_per_uncached_creator(client, respx_mock):
    from app.services import score_batch

    snapshots = [
        SnapshotInput(
            content_id=BIG + i,
            creator_uid=BIG + uid,
            platform="douyin",
            captured_at="2026-12-09T00:00:00Z",
            source_type="search",
        )
        for i, uid in enumerate([1, 1, 2, 3])
    ]
    rows = score_batch(snapshots, CFG.platform_floor_we)
    old = aweme(BIG + 1)
    old["statistics"]["digg_count"] += 10
    home = respx_mock.get(API + "/douyin/app/v3/fetch_user_post_videos").mock(
        return_value=envelope({"aweme_list": [aweme(), old]})
    )
    async with AdapterRegistry(CFG, client=client) as registry:
        cached = {("douyin", str(BIG + 3)): 90}
        medians, errors = await registry.fetch_baseline_medians(
            rows, {("douyin", str(BIG + 2))}, cached
        )
    assert not errors and home.call_count == 1
    assert home.calls[0].request.url.params["sec_user_id"] == str(BIG + 1)
    assert medians == {("douyin", str(BIG + 1)): 68, **cached}


@pytest.mark.asyncio
async def test_tiktok_numeric_creator_resolves_to_profile_for_baseline(
    client, respx_mock
):
    api = API + "/tiktok/app/v3/"
    profile = respx_mock.get(api + "handler_user_profile").mock(
        return_value=envelope({"user": {"sec_uid": "MS4abc"}})
    )
    home = respx_mock.get(api + "fetch_user_post_videos").mock(
        return_value=envelope({"aweme_list": [aweme()]})
    )
    (summary,) = await TikTokAdapter(
        CFG, client=client
    ).fetch_creator_recent_for_baseline(BIG)
    assert summary.content_id == str(BIG) and summary.plays == 98765
    assert profile.calls[0].request.url.params["user_id"] == str(BIG)
    assert home.calls[0].request.url.params["sec_user_id"] == "MS4abc"
