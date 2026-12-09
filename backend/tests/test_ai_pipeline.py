import json
from datetime import UTC, datetime

import httpx
import pytest
import pytest_asyncio

from app.engine import (
    AIStatus,
    EngineConfig,
    NicheRuleConfig,
    NormalizedContent,
    ScoredItem,
    Stage2Result,
)
from app.services.ai_pipeline import AIPipeline, select_funnel_candidates

NOW = datetime(2026, 12, 9, tzinfo=UTC)
LLM = "https://llm.test/v1/chat/completions"
ASR = "https://asr.test/transcribe"
RULES = [
    NicheRuleConfig(
        slug="aroma",
        name="香薰",
        positive_rules="无火香薰",
        negative_rules="化工原料批发",
    ),
    NicheRuleConfig(
        slug="pet_non_food",
        name="宠物用品(非食品)",
        positive_rules=["宠物玩具"],
        negative_rules=["猫粮"],
    ),
]
DEEP = {
    "ai_product_type": "藤条香薰",
    "ai_selling_points": ["小瓶", "低浓度"],
    "ai_target_scene": "卧室",
    "ai_visual_hook": "灯下展示玻璃纹理",
    "ai_summary": "前两秒以透光细节吸引停留",
    "ai_tags": ["卧室", "开箱"],
}


def first(confidence=0.9, relevant=True):
    return {
        "is_relevant": relevant,
        "confidence": confidence,
        "matched_niche_slugs": ["aroma"] if relevant else [],
        "reject_reason": None if relevant else "宠物食品",
    }


def complete(result):
    return httpx.Response(
        200,
        json={
            "choices": [
                {"message": {"content": json.dumps(result, ensure_ascii=False)}}
            ]
        },
    )


def post(platform="douyin", kind="video", post_id="1928374655647382910", **changes):
    return NormalizedContent(
        platform=platform,
        content_id=post_id,
        creator_uid="1928374655647382911",
        content_type=kind,
        title="卧室香薰",
        body_text="整段图文说明",
        hashtags=["睡前"],
        cover_url="https://images.test/cover",
        media_urls=[f"https://images.test/{i}" for i in range(5)],
        **changes,
    )


def scored(post_id, niches=("aroma",), velocity=1, outlier=1, platform="douyin"):
    return ScoredItem(
        platform=platform,
        content_id=post_id,
        creator_uid=9,
        captured_at=NOW,
        published_at=NOW,
        ai_status="pending",
        source_type="search",
        niche_slugs=list(niches),
        weighted_engagement=1,
        delta_we_12h=120,
        velocity_per_hour=10,
        norm_velocity_score=velocity,
        outlier_score=outlier,
        trending_eligible=False,
        outlier_eligible=False,
    )


@pytest_asyncio.fixture
async def pipeline(tmp_path):
    cfg = EngineConfig(
        llm_api_base="https://llm.test/v1",
        llm_api_key="model-key",
        stage1_model="fast",
        stage2_model="strong",
        asr_enabled=True,
        asr_api_url=ASR,
        asr_api_key="asr-key",
        media_storage_dir=tmp_path,
    )
    async with httpx.AsyncClient(trust_env=False) as client:
        yield AIPipeline(cfg, client)


def test_funnel_per_niche_union_distinct_platform_and_hard_limit():
    # Opposite rankings give 12 + 8 distinct posts; overlapping rankings give 12.
    rows = [scored(i, velocity=100 - i, outlier=i) for i in range(34)]
    selected = select_funnel_candidates(rows + rows)
    assert [r.content_id for r in selected] == [
        str(i) for i in [*range(12), *range(33, 25, -1)]
    ]
    rows = [
        scored(i, niches=["aroma", "jewelry"], velocity=i, outlier=i) for i in range(34)
    ]
    assert len(select_funnel_candidates(rows)) == 12
    rows = [
        scored(n * 50 + i, niches=[f"n{n}"], velocity=i, outlier=40 - i)
        for n in range(5)
        for i in range(40)
    ]
    selected = select_funnel_candidates(rows, max_items=500)
    assert len({r.key for r in selected}) == 60 and {
        r.niche_slugs[0] for r in selected
    } == {f"n{i}" for i in range(5)}
    assert select_funnel_candidates(rows, max_items=0) == []
    assert len(select_funnel_candidates([scored(1), scored(1, platform="tiktok")])) == 2


@pytest.mark.asyncio
async def test_full_multimodal_contract_and_local_archived_media(
    pipeline, tmp_path, respx_mock
):
    (tmp_path / "cover.png").write_bytes(b"PNG")
    item = post(
        "xiaohongshu",
        "image_post",
        cover_oss_url="/media/cover.png",
        media_oss_urls=[f"https://oss.test/{i}" for i in range(4)],
    )
    calls = respx_mock.post(LLM).mock(
        side_effect=[complete(first(0.5)), complete(DEEP)]
    )
    result = await pipeline.analyze(
        item, RULES, scored(item.content_id, platform=item.platform)
    )
    assert result.ai_status == AIStatus.RELEVANT and result.ai_analyzed_at
    assert result.stage2 == Stage2Result(**DEEP)
    requests = [json.loads(c.request.content) for c in calls.calls]
    assert [r["model"] for r in requests] == ["fast", "strong"]
    assert requests[0]["response_format"]["type"] == "json_object"
    assert calls.calls[0].request.headers["authorization"] == "Bearer model-key"
    for req in requests:
        parts = req["messages"][1]["content"]
        assert [p["image_url"]["url"] for p in parts if p["type"] == "image_url"] == [
            "data:image/png;base64,UE5H",
            "https://oss.test/0",
            "https://oss.test/1",
            "https://oss.test/2",
        ]
        assert json.loads(parts[0]["text"]) == {
            "content_type": "image_post",
            "title": item.title,
            "body_text": item.body_text,
            "hashtags": item.hashtags,
            "creator_nickname": item.creator_nickname,
        }
    system = requests[0]["messages"][0]["content"]
    assert all(
        word in system
        for word in (
            "无火香薰",
            "化工原料批发",
            "宠物玩具",
            "猫粮",
            "狗粮",
            "罐头",
            "冻干",
            "零食",
            "营养品",
            "医疗科普",
            "纯晒宠",
            "pet_non_food",
        )
    )
    trend = json.loads(requests[1]["messages"][1]["content"][-1]["text"])
    assert trend["delta_we_12h"] == 120 and trend["outlier_score"] == 1


@pytest.mark.asyncio
async def test_rejected_stops_after_fast_model(pipeline, respx_mock):
    calls = respx_mock.post(LLM).mock(return_value=complete(first(0.2, False)))
    item = post()
    item.title = "冻干猫粮测评"
    result = await pipeline.analyze(item, RULES)
    assert (
        result.ai_status == AIStatus.IRRELEVANT
        and result.stage1.reject_reason == "宠物食品"
    )
    assert result.stage2 is None and result.ai_analyzed_at and calls.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [AIStatus.IRRELEVANT, AIStatus.RELEVANT])
async def test_cache_survives_json_round_trip_and_zero_requests(
    pipeline, respx_mock, status
):
    item = post(
        ai_analyzed_at=NOW,
        ai_status=status,
        stage1=first(relevant=status == AIStatus.RELEVANT),
        stage2=DEEP if status == AIStatus.RELEVANT else None,
    )
    cached = NormalizedContent.model_validate_json(item.model_dump_json())
    result = await pipeline.analyze(cached, RULES)
    assert result.ai_analyzed_at == NOW and result.ai_status == status
    assert (
        result.stage1 == item.stage1
        and result.stage2 == item.stage2
        and not respx_mock.calls
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("platform", "kind", "confidence", "enabled", "enrich"),
    [
        ("douyin", "video", 0.74, True, True),
        ("tiktok", "video", 0.1, True, True),
        ("douyin", "video", 0.75, True, False),
        ("douyin", "video", 0.5, False, False),
        ("wechat_channels", "video", 0.1, True, False),
        ("xiaohongshu", "video", 0.1, True, False),
        ("tiktok", "image_post", 0.2, True, False),
    ],
)
async def test_asr_routing_and_second_pass(
    platform, kind, confidence, enabled, enrich, pipeline, respx_mock
):
    pipeline.config.asr_enabled = enabled
    item = post(platform, kind)
    responses = [complete(first(confidence)), complete(DEEP)]
    if enrich:
        responses.append(complete({**DEEP, "ai_summary": "口播说明了工艺"}))
        asr = respx_mock.post(ASR).mock(
            return_value=httpx.Response(200, json={"text": "手工吹制瓶身"})
        )
    llm = respx_mock.post(LLM).mock(side_effect=responses)
    result = await pipeline.analyze(item, RULES)
    if enrich:
        assert [str(c.request.url) for c in respx_mock.calls] == [LLM, LLM, ASR, LLM]
        assert (
            json.loads(asr.calls[0].request.content)["media_url"] == item.media_urls[0]
        )
        assert asr.calls[0].request.headers["authorization"] == "Bearer asr-key"
        assert (
            "手工吹制瓶身"
            in json.loads(llm.calls[2].request.content)["messages"][1]["content"][-1][
                "text"
            ]
        )
        assert result.stage2.ai_summary == "口播说明了工艺"
    else:
        assert llm.call_count == 2 and result.stage2.ai_summary == DEEP["ai_summary"]


@pytest.mark.asyncio
async def test_optional_asr_failure_preserves_visual_analysis(pipeline, respx_mock):
    respx_mock.post(LLM).mock(side_effect=[complete(first(0.3)), complete(DEEP)])
    respx_mock.post(ASR).mock(return_value=httpx.Response(503))
    result = await pipeline.analyze(post(), RULES)
    assert result.ai_status == AIStatus.RELEVANT and result.stage2 == Stage2Result(
        **DEEP
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malformed",
    [
        {"choices": []},
        {"choices": [{"message": {"content": "invalid JSON"}}]},
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {**first(), "matched_niche_slugs": ["unknown"]}
                        )
                    }
                }
            ]
        },
    ],
)
async def test_batch_isolates_errors_and_enforces_configured_quota(
    malformed, pipeline, respx_mock
):
    pipeline.config.max_ai_items_per_batch = 2
    items = [post(post_id=str(i)) for i in range(3)]
    scores = [scored(i, velocity=3 - i) for i in range(3)]
    route = respx_mock.post(LLM).mock(
        side_effect=[
            httpx.Response(200, json=malformed),
            complete(first()),
            complete(DEEP),
        ]
    )
    result = await pipeline.analyze_batch(scores, {i.key: i for i in items}, RULES)
    assert result[items[0].key].ai_status == AIStatus.FAILED
    assert result[items[0].key].ai_analyzed_at is None
    assert result[items[1].key].ai_status == AIStatus.RELEVANT
    assert items[2].key not in result and route.call_count == 3


@pytest.mark.asyncio
async def test_flat_backend_cache_reuses_breakdown(pipeline, respx_mock):
    fields = post().model_dump(exclude={"stage2"})
    cached = NormalizedContent(
        **{**fields, **DEEP, "ai_status": "relevant", "ai_analyzed_at": NOW}
    )
    result = await pipeline.analyze(cached, RULES)
    assert result.ai_analyzed_at == NOW and result.stage2 == Stage2Result(**DEEP)
    assert not respx_mock.calls


@pytest.mark.asyncio
async def test_offline_search_to_ai_and_ranked_snapshot(pipeline, respx_mock):
    from app.adapters import MockPlatformAdapter
    from app.engine import SnapshotInput
    from app.services import score_batch

    (item,) = await MockPlatformAdapter("xiaohongshu").search_contents("香薰", 1)
    # The search job supplies the niche for its configured keyword.
    snapshot = SnapshotInput(
        **{**item.model_dump(), "niche_slugs": ["aroma"], "captured_at": NOW}
    )
    (row,) = score_batch([snapshot], pipeline.config.platform_floor_we)
    assert not row.trending_eligible and not row.outlier_eligible
    respx_mock.post(LLM).mock(side_effect=[complete(first()), complete(DEEP)])
    analysis = (await pipeline.analyze_batch([row], {item.key: item}, RULES))[item.key]
    snapshot.ai_status = analysis.ai_status
    snapshot.niche_slugs = analysis.stage1.matched_niche_slugs
    (ranked,) = score_batch([snapshot], pipeline.config.platform_floor_we)
    assert ranked.trending_eligible and ranked.outlier_eligible
    assert ranked.content_id == "1928374655647382910" and ranked.niche_slugs == [
        "aroma"
    ]
