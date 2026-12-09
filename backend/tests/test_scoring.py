from datetime import UTC, datetime, timedelta
from math import expm1

import pytest

from app.engine import EngineConfig, Platform, ScoredItem, SnapshotInput
from app.services.scoring import (
    compute_norm_scores,
    compute_outlier,
    compute_velocity,
    compute_weighted_engagement,
    detect_dark_horse_candidates,
    is_outlier_eligible,
    is_trending_eligible,
    score_batch,
    select_lazy_baseline_candidates,
    select_selective_retrack_ids,
)

NOW = datetime(2026, 12, 9, 8, tzinfo=UTC)
HOUR = timedelta(hours=1)


def scored(post_id=1, platform="douyin", **changes):
    data = {
        "content_id": post_id,
        "creator_uid": post_id,
        "platform": platform,
        "ai_status": "relevant",
        "niche_slugs": ["jewelry"],
        "weighted_engagement": 1500,
        "delta_we_12h": 30,
        "velocity_per_hour": 40,
        "outlier_score": 3,
        "captured_at": NOW,
        "published_at": NOW - HOUR,
        "trending_eligible": True,
        "outlier_eligible": True,
        "source_type": "search",
    }
    return ScoredItem(**{**data, **changes})


@pytest.mark.parametrize(("collects", "expected"), [(0, 40), (None, 44), (4, 60)])
def test_collects_zero_vs_missing(collects, expected):
    assert compute_weighted_engagement(14, 2, collects, 4) == expected


@pytest.mark.parametrize(
    ("age", "prev_we", "interval", "result"),
    [
        (8, None, None, (0, 12)),
        (1, None, None, (0, 30)),
        (None, None, None, (0, 30)),
        (25, 0, 12, (120, 10)),
        (25, 96, 2, (24, 12)),
        (25, 96, 0.1, (24, 24)),
        (25, 200, 12, (0, 0)),
    ],
)
def test_velocity_real_intervals(age, prev_we, interval, result):
    assert (
        compute_velocity(
            120,
            NOW,
            None if age is None else NOW - age * HOUR,
            prev_we,
            None if interval is None else NOW - interval * HOUR,
        )
        == result
    )


def test_log_percentile_interpolation_history_window_and_platform_partition():
    # Platform log samples [0, 1, 2, 3, 4]: P5=0.2 and P99=3.96.
    sample = scored(velocity_per_hour=expm1(2))
    other = scored(platform="tiktok", velocity_per_hour=1e9)
    history = {
        "douyin": [
            0,
            (NOW - timedelta(days=7), expm1(1)),
            expm1(3),
            expm1(4),
            (NOW - timedelta(days=7, seconds=1), 1e50),
            (NOW + HOUR, 1e50),
        ]
    }
    result = compute_norm_scores([sample, other], history)
    assert result[sample.key] == pytest.approx(100 * 1.8 / 3.76)
    assert result[other.key] == 0
    assert compute_norm_scores([]) == {}


def test_norm_clamp_and_minimum_log_span():
    low, mid, high = [scored(i, velocity_per_hour=expm1(i)) for i in (0, 1, 4)]
    scores = compute_norm_scores([low, mid, high])
    assert scores[low.key] == 0 and scores[high.key] == 100
    almost = scored(2, velocity_per_hour=expm1(0.1))
    assert compute_norm_scores([low, almost])[almost.key] == pytest.approx(9.5)


@pytest.mark.parametrize(
    ("age", "status", "we", "outlier", "trending", "dark"),
    [
        (72, "relevant", 300, 3, True, True),
        (72.01, "relevant", 300, 3, False, False),
        (-1, "relevant", 300, 3, False, False),
        (None, "relevant", 300, 3, False, False),
        (0, "pending", 300, 3, False, False),
        (0, "irrelevant", 400, 4, False, False),
        (0, "failed", 400, 4, False, False),
        (0, "relevant", 299, 99, False, False),
        (1, "relevant", 300, 2.999, True, False),
    ],
)
def test_two_boards_share_age_ai_and_floor(age, status, we, outlier, trending, dark):
    published = None if age is None else NOW - age * HOUR
    assert is_trending_eligible(published, NOW, status, we, 300) is trending
    assert is_outlier_eligible(published, NOW, status, we, 300, outlier) is dark


def test_outlier_floor_and_batch_entrypoint():
    assert compute_outlier(900, 0, 300) == compute_outlier(900, None, 300) == 3
    assert compute_outlier(900, 450, 300) == 2
    with pytest.raises(ValueError):
        compute_outlier(100, 0, 0)
    rows = [
        SnapshotInput(
            platform="wechat_channels",
            content_id=1928374655647382910 + i,
            creator_uid="v2_ab@finder",
            source_type="billboard",
            niche_slugs=["aroma"],
            ai_status="relevant",
            captured_at=NOW,
            published_at=NOW - HOUR * 20,
            likes=1200 * i,
            median_we=350,
            prev_we=0,
            prev_captured_at=NOW - HOUR * 12,
        )
        for i in range(2)
    ]
    a, b = score_batch(rows, EngineConfig().platform_floor_we)
    assert a.norm_velocity_score == 0 and not a.trending_eligible
    assert b.norm_velocity_score == 100 and b.trending_eligible and b.outlier_eligible
    assert (
        b.delta_we_12h == b.weighted_engagement == 1200 and b.velocity_per_hour == 100
    )
    assert b.content_id == "1928374655647382911" and b.niche_slugs == ["aroma"]
    assert b.source_type == "billboard" and b.outlier_score == pytest.approx(1200 / 350)


def test_lazy_baseline_cap_and_key_scope():
    rows = [scored(i, p, velocity_per_hour=i) for p in Platform for i in range(40)]
    rows.append(scored(200, source_type="seed", velocity_per_hour=1e6))
    chosen = select_lazy_baseline_candidates(rows + rows, {("douyin", "39")})
    assert len(chosen) == 80
    assert [x.content_id for x in chosen if x.platform == "douyin"] == [
        str(i) for i in range(38, 18, -1)
    ]
    assert select_lazy_baseline_candidates(rows, set(), 0) == []
    assert select_lazy_baseline_candidates(rows, set(), 1)[0].velocity_per_hour == 39


def test_selective_retrack_source_age_floor_and_per_platform_limit():
    floors = EngineConfig().platform_floor_we
    rows = [
        scored(
            i,
            p,
            published_at=NOW - 72 * HOUR,
            weighted_engagement=floors[p] / 2,
            velocity_per_hour=i,
            source_type="billboard" if i % 2 else "search",
        )
        for p in Platform
        for i in range(60)
    ]
    excluded = [
        scored(100, velocity_per_hour=1e6, **fields)
        for fields in (
            {"source_type": "seed"},
            {"weighted_engagement": 749},
            {"published_at": NOW - 73 * HOUR},
        )
    ]
    keys = select_selective_retrack_ids(excluded + rows + rows, NOW, floors, 500)
    assert len(keys) == 200
    assert set(keys) == {(p, str(i)) for p in Platform for i in range(10, 60)}
    assert len(select_selective_retrack_ids(rows, NOW, floors, 2)) == 8


def test_dark_horse_counts_distinct_eligible_posts_at_capture_time():
    rows = [
        scored(1, creator_uid="author", captured_at=NOW - 14 * 24 * HOUR),
        scored(2, creator_uid="author", source_type="billboard"),
        scored(
            3, creator_uid="author", captured_at=NOW - timedelta(days=14, seconds=1)
        ),
        scored(4, creator_uid="author", source_type="seed"),
        scored(5, creator_uid="author", captured_at=NOW + HOUR),
        scored(
            6, creator_uid="author", trending_eligible=False, outlier_eligible=False
        ),
        scored(7, creator_uid="one-hit"),
    ]
    rows.extend([scored(i, "tiktok", creator_uid="author") for i in (1, 2, 3)])
    assert detect_dark_horse_candidates(rows + rows, {("tiktok", "author")}, NOW) == {
        ("douyin", "author"): 2
    }
    assert detect_dark_horse_candidates(rows + rows, set(), NOW, min_hits=3) == {
        ("tiktok", "author"): 3
    }
