"""Pure scoring and selection over one batch. All identity keys include the platform."""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from math import floor, log1p

from app.engine import AIStatus, Platform, ScoredItem, SnapshotInput, SourceType

Key = tuple[Platform, str]
# Numeric samples are a caller-projected 7-day window. Timestamped samples are filtered here.
History = Mapping[Platform, Iterable[float | tuple[datetime, float]]]


def compute_weighted_engagement(
    likes: int, comments: int, collects: int | None, shares: int
) -> int:
    if collects is None:
        return likes + 3 * comments + 6 * shares
    return likes + 3 * comments + 5 * collects + 5 * shares


def compute_velocity(
    we: float,
    captured_at: datetime,
    published_at: datetime | None = None,
    prev_we: float | None = None,
    prev_captured_at: datetime | None = None,
) -> tuple[float, float]:
    """Return observed delta and hourly velocity. No previous observation means zero observed delta."""
    if prev_we is not None and prev_captured_at is not None:
        delta = max(we - prev_we, 0)
        hours = (captured_at - prev_captured_at).total_seconds() / 3600
        return delta, delta / max(hours, 1)
    age = (captured_at - (published_at or captured_at)).total_seconds() / 3600
    return 0.0, we / max(age + 2, 4)


def _percentile(sorted_values: list[float], q: float) -> float:
    position = q * (len(sorted_values) - 1)
    lower = floor(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    return sorted_values[lower] + (position - lower) * (
        sorted_values[upper] - sorted_values[lower]
    )


def compute_norm_scores(
    items: Sequence[ScoredItem], historical_velocities: History | None = None
) -> dict[Key, float]:
    if not items:
        return {}
    now = max(item.captured_at for item in items)
    samples = defaultdict(list)
    for item in items:
        samples[item.platform].append(log1p(item.velocity_per_hour))
    for platform, history in (historical_velocities or {}).items():
        for entry in history:
            if isinstance(entry, tuple):
                when, velocity = entry
                if not now - timedelta(days=7) <= when <= now:
                    continue
            else:
                velocity = entry
            samples[platform].append(log1p(velocity))

    bounds = {}
    for platform, values in samples.items():
        values.sort()
        low, high = _percentile(values, 0.05), _percentile(values, 0.99)
        bounds[platform] = low, max(high - low, 1)
    result = {}
    for item in items:
        low, span = bounds[item.platform]
        score = 100 * (log1p(item.velocity_per_hour) - low) / span
        result[item.key] = min(100.0, max(0.0, score))
    return result


def compute_outlier(we: float, median_we: float | None, floor_we: float) -> float:
    if floor_we <= 0:
        raise ValueError("floor_we must be positive")
    return we / max(median_we or 0.0, floor_we)


def _recent(when: datetime | None, now: datetime, window: timedelta) -> bool:
    return when is not None and now - window <= when <= now


def is_trending_eligible(published_at, now, ai_status, we, floor_we) -> bool:
    return (
        ai_status == AIStatus.RELEVANT
        and we >= floor_we
        and _recent(published_at, now, timedelta(hours=72))
    )


def is_outlier_eligible(published_at, now, ai_status, we, floor_we, outlier) -> bool:
    return outlier >= 3 and is_trending_eligible(
        published_at, now, ai_status, we, floor_we
    )


def score_batch(
    snapshots: Iterable[SnapshotInput],
    floor_we_map: Mapping[Platform, float],
    historical_velocities: History | None = None,
) -> list[ScoredItem]:
    items = []
    for row in snapshots:
        floor_we = floor_we_map[row.platform]
        we = compute_weighted_engagement(
            row.likes, row.comments, row.collects, row.shares
        )
        delta, velocity = compute_velocity(
            we, row.captured_at, row.published_at, row.prev_we, row.prev_captured_at
        )
        outlier = compute_outlier(we, row.median_we, floor_we)
        trending = is_trending_eligible(
            row.published_at, row.captured_at, row.ai_status, we, floor_we
        )
        items.append(
            ScoredItem(
                **row.model_dump(),
                weighted_engagement=we,
                delta_we_12h=delta,
                velocity_per_hour=velocity,
                outlier_score=outlier,
                trending_eligible=trending,
                outlier_eligible=trending and outlier >= 3,
            )
        )
    scores = compute_norm_scores(items, historical_velocities)
    for item in items:
        item.norm_velocity_score = scores[item.key]
    return items


def _top_by_platform(items: Iterable[ScoredItem], limit: int) -> list[ScoredItem]:
    counts = defaultdict(int)
    seen = set()
    result = []
    for item in sorted(items, key=lambda x: (-x.velocity_per_hour, x.key)):
        if counts[item.platform] < limit and item.key not in seen:
            seen.add(item.key)
            counts[item.platform] += 1
            result.append(item)
    return result


def select_lazy_baseline_candidates(
    items: Iterable[ScoredItem],
    known_seed_keys: Collection[Key],
    per_platform_limit: int = 20,
) -> list[ScoredItem]:
    candidates = (
        item
        for item in items
        if item.source_type != SourceType.SEED
        and item.creator_key not in known_seed_keys
    )
    return _top_by_platform(candidates, min(20, per_platform_limit))


def select_selective_retrack_ids(
    items: Iterable[ScoredItem],
    now: datetime,
    floor_we_map: Mapping[Platform, float],
    per_platform_cap: int = 50,
) -> list[Key]:
    candidates = (
        item
        for item in items
        if item.source_type != SourceType.SEED
        and _recent(item.published_at, now, timedelta(hours=72))
        and item.weighted_engagement >= 0.5 * floor_we_map[item.platform]
    )
    return [
        item.key for item in _top_by_platform(candidates, min(50, per_platform_cap))
    ]


def detect_dark_horse_candidates(
    records: Iterable[ScoredItem],
    known_seed_keys: Collection[Key],
    now: datetime,
    window_days: int = 14,
    min_hits: int = 2,
) -> dict[Key, int]:
    hits = defaultdict(set)
    for row in records:
        if (
            row.source_type != SourceType.SEED
            and row.creator_key not in known_seed_keys
            and (row.trending_eligible or row.outlier_eligible)
            and _recent(row.captured_at, now, timedelta(days=window_days))
        ):
            hits[row.creator_key].add(row.content_id)
    return {
        creator: len(posts) for creator, posts in hits.items() if len(posts) >= min_hits
    }
