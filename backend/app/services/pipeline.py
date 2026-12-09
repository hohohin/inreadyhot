"""Collect a half-day of observations and publish one consistent dashboard batch."""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from time import monotonic
from urllib.parse import urlencode
from uuid import uuid4
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters import AdapterRegistry, MediaArchiver, run_isolated_tasks
from app.config import Settings
from app.db.models import Content, ContentNiche, ContentSnapshot, CrawlBatch, Niche, SeedCreator
from app.db.writes import insert_for
from app.engine import (
    AIStatus,
    DigestPayload,
    DigestSection,
    NicheRuleConfig,
    Platform,
    ScoredItem,
    SnapshotInput,
    SourceType,
)
from app.services.ai_pipeline import AIPipeline, select_funnel_candidates
from app.services.hermes_hook import on_batch_complete, render_markdown
from app.services.scoring import (
    compute_outlier,
    compute_weighted_engagement,
    detect_dark_horse_candidates,
    is_outlier_eligible,
    is_trending_eligible,
    score_batch,
    select_lazy_baseline_candidates,
    select_selective_retrack_ids,
)

logger = logging.getLogger(__name__)
WEEK = timedelta(days=7)
# The scheduler and manual trigger share a session factory. Keep their snapshots ordered,
# and retain short-lived baselines even when a run owns and closes its adapters.
_batch_locks = WeakKeyDictionary()
_baseline_caches = WeakKeyDictionary()


def _utc(value):
    # SQLite returns naive timestamps for UTC columns.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def _start_batch(db, now, timezone, batch_id, batch_key):
    if batch_id is not None:
        batch = await db.get(CrawlBatch, batch_id)
        if batch is None:
            raise ValueError(f"Unknown crawl batch {batch_id}")
        batch.started_at, batch.finished_at, batch.status = now, None, "running"
        return batch.id

    values = {"scheduled_at": now, "started_at": now, "status": "running"}
    if batch_key is None:
        local = now.astimezone(ZoneInfo(timezone))
        if local.hour < 8:
            local -= timedelta(days=1)
            hour = 20
        else:
            hour = 8 if local.hour < 20 else 20
        batch_key = f"{local:%Y-%m-%d}_{hour:02d}"
        insert = insert_for(db, CrawlBatch).values(batch_key=batch_key, **values)
        batch_id = await db.scalar(
            insert.on_conflict_do_nothing(index_elements=["batch_key"]).returning(CrawlBatch.id)
        )
        if batch_id is not None:
            return batch_id
        batch_key += "_" + uuid4().hex[:17]
    batch = CrawlBatch(batch_key=batch_key, **values)
    db.add(batch)
    await db.flush()
    return batch.id


async def _memberships(db, content_ids):
    slugs = defaultdict(list)
    rows = await db.execute(
        select(ContentNiche.content_pk_id, Niche.slug)
        .join(Niche)
        .where(ContentNiche.content_pk_id.in_(content_ids), Niche.is_active)
        .order_by(Niche.id)
    )
    for pk, slug in rows:
        slugs[pk].append(slug)
    return slugs


def _floor(platform, niches, defaults):
    return min(
        (n.platform_floor_we.get(platform, defaults[platform]) for n in niches),
        default=defaults[platform],
    )


def _observation(content, when, we, velocity, outlier, slugs, floor):
    published = _utc(content.published_at) if content.published_at else None
    eligible = (published, when, content.ai_status, we, floor)
    return ScoredItem(
        platform=content.platform,
        content_id=content.content_id,
        creator_uid=content.creator_uid,
        captured_at=when,
        published_at=published,
        source_type=content.source_type,
        ai_status=content.ai_status,
        niche_slugs=slugs,
        weighted_engagement=we,
        delta_we_12h=0,
        velocity_per_hour=velocity,
        outlier_score=outlier,
        trending_eligible=is_trending_eligible(*eligible),
        outlier_eligible=is_outlier_eligible(*eligible, outlier),
    )


async def _retrack(db, platform, seen, now, niches, defaults):
    minimum = min(_floor(platform, niches.values(), defaults), defaults[platform])
    query = select(Content).where(
        Content.platform == platform,
        Content.source_type != SourceType.SEED,
        Content.published_at.between(now - timedelta(hours=72), now),
        Content.latest_we >= 0.5 * minimum,
        Content.content_id.not_in(seen),
    )
    rows = (await db.scalars(query)).all()
    slugs = await _memberships(db, [row.id for row in rows])
    candidates = []
    for row in rows:
        threshold = _floor(platform, (niches[s] for s in slugs[row.id] if s in niches), defaults)
        if row.latest_we >= 0.5 * threshold:
            candidates.append(
                _observation(
                    row,
                    now,
                    row.latest_we,
                    row.latest_velocity,
                    row.latest_outlier,
                    slugs[row.id],
                    threshold,
                )
            )
    by_key = {item.key: item for item in candidates}
    selected = select_selective_retrack_ids(
        candidates, now, {platform: minimum}, per_platform_cap=50
    )
    return [by_key[key] for key in selected]


def _call_counter(adapter, owned, stat):
    calls = getattr(adapter, "calls", None)
    if isinstance(calls, list):
        start = len(calls)
        return lambda: len(calls) - start
    if owned:
        # Include HTTP retries, search detail fan-out and lazy baseline requests.
        count = 0

        async def count_request(request):
            nonlocal count
            count += 1

        adapter.client.event_hooks["request"].append(count_request)
        return lambda: count
    # An injected adapter can also implement the public methods without HTTPX.
    return lambda: stat["api_calls"]


async def _crawl_platform(sessions, adapter, archiver, platform, seeds, niches, config, now, stat):
    started = monotonic()
    items, refreshed = {}, {}

    def collect(item, slugs, source):
        if item.platform != platform or not all(
            isinstance(value, str) for value in (item.content_id, item.creator_uid)
        ):
            raise ValueError("Adapter returned an invalid platform or identifier")
        previous = items.get(item.content_id)
        combined = list(dict.fromkeys([*(previous.niche_slugs if previous else []), *slugs]))
        if previous is not None and previous.source_type == SourceType.SEED:
            source = SourceType.SEED
        items[item.content_id] = item.model_copy(
            update={"niche_slugs": combined, "source_type": source}
        )

    try:
        slug_by_id = {n.id: n.slug for n in niches.values()}
        for (p, uid), entries in seeds.items():
            if p != platform:
                continue
            stat["api_calls"] += 1
            posts = await adapter.fetch_creator_posts(uid, limit=10)
            slugs = [slug_by_id[s.niche_id] for s in entries if s.niche_id in slug_by_id]
            for post in posts:
                collect(post, slugs, SourceType.SEED)
            stale = [
                s.id
                for s in entries
                if s.median_updated_at is None or now - _utc(s.median_updated_at) >= WEEK
            ]
            if posts and stale:
                value = median(
                    compute_weighted_engagement(p.likes, p.comments, p.collects, p.shares)
                    for p in posts
                )
                refreshed.update(dict.fromkeys(stale, value))

        keywords = defaultdict(list)
        for niche in niches.values():
            for keyword in niche.platform_keywords.get(platform.value, []):
                keywords[keyword].append(niche.slug)
        for keyword, slugs in keywords.items():
            stat["api_calls"] += 1
            posts = await adapter.search_contents(
                keyword, max_pages=config.max_search_pages_per_keyword
            )
            for post in posts:
                collect(post, slugs, SourceType.SEARCH)

        async with sessions() as reader:
            retrack = await _retrack(
                reader, platform, list(items), now, niches, config.platform_floor_we
            )
        for previous in retrack:
            stat["api_calls"] += 1
            post = await adapter.fetch_content_detail(
                previous.content_id, source_type=previous.source_type
            )
            if post.content_id != previous.content_id:
                raise ValueError("Detail response has a different content_id")
            collect(post, previous.niche_slugs, previous.source_type)

        if archiver is not None:
            for key, item in items.items():
                try:
                    items[key] = await archiver.archive(item)
                except Exception:
                    logger.exception("Media archival failed for %s", item.key)
        stat["fetched"] = len(items)
        return items, refreshed
    finally:
        stat["duration_seconds"] = monotonic() - started
        stat["duration_ms"] = round(stat["duration_seconds"] * 1000)


async def _store_contents(db, platform, items, niches, now):
    if not items:
        return {}
    existing = (
        await db.scalars(
            select(Content).where(
                Content.platform == platform, Content.content_id.in_(items.keys())
            )
        )
    ).all()
    existing_slugs = await _memberships(db, [c.id for c in existing])
    fields = {
        "content_type",
        "creator_uid",
        "creator_nickname",
        "title",
        "body_text",
        "hashtags",
        "published_at",
        "origin_url",
        "source_type",
    }
    values = []
    for item in items.values():
        data = item.model_dump(include=fields | {"content_id", "cover_oss_url", "media_oss_urls"})
        if data["published_at"] is not None:
            data["published_at"] = _utc(data["published_at"])
        values.append({**data, "platform": platform, "first_seen_at": now})
    insert = insert_for(db, Content)
    incoming = insert.excluded
    changes = {field: incoming[field] for field in fields}
    changes.update(
        updated_at=now,
        source_type=case(
            (Content.source_type == SourceType.SEED, Content.source_type),
            else_=incoming.source_type,
        ),
        cover_oss_url=func.coalesce(func.nullif(incoming.cover_oss_url, ""), Content.cover_oss_url),
        media_oss_urls=case(
            (incoming.media_oss_urls != [], incoming.media_oss_urls), else_=Content.media_oss_urls
        ),
    )
    rows = await db.scalars(
        insert.on_conflict_do_update(
            index_elements=["platform", "content_id"], set_=changes
        ).returning(Content),
        values,
        execution_options={"populate_existing": True, "render_nulls": True},
    )
    records, links = {}, []
    for row in rows:
        item = items[row.content_id]
        records[item.key] = row
        for slug in item.niche_slugs:
            if slug in niches:
                links.append(
                    {"content_pk_id": row.id, "niche_id": niches[slug].id, "match_source": "crawl"}
                )
        item.niche_slugs = list(dict.fromkeys([*item.niche_slugs, *existing_slugs[row.id]]))
        item.source_type, item.ai_status = row.source_type, row.ai_status
        item.ai_analyzed_at = row.ai_analyzed_at
        item.cover_oss_url, item.media_oss_urls = row.cover_oss_url, row.media_oss_urls
    if links:
        await db.execute(
            insert_for(db, ContentNiche).on_conflict_do_nothing(
                index_elements=["content_pk_id", "niche_id"]
            ),
            links,
        )
    return records


async def _score(
    db, batch_id, now, items, records, registry, known, cache, niches, defaults, stats
):
    snap = ContentSnapshot
    ranked = (
        select(
            snap.content_pk_id,
            snap.weighted_engagement,
            snap.captured_at,
            func.row_number()
            .over(
                partition_by=snap.content_pk_id, order_by=(snap.captured_at.desc(), snap.id.desc())
            )
            .label("rank"),
        )
        .where(
            snap.content_pk_id.in_([r.id for r in records.values()]),
            snap.batch_id != batch_id,
            snap.captured_at <= now,
        )
        .subquery()
    )
    prev = {r.content_pk_id: r for r in await db.execute(select(ranked).where(ranked.c.rank == 1))}
    history = defaultdict(list)
    for p, velocity in await db.execute(
        select(Content.platform, snap.velocity_per_hour)
        .join(snap)
        .where(
            snap.captured_at.between(now - WEEK, now),
            snap.batch_id != batch_id,
        )
    ):
        history[Platform(p)].append(float(velocity))

    cached = {key: value for key, (_, value) in cache.items()}
    inputs = []
    for key, item in items.items():
        last = prev.get(records[key].id)
        inputs.append(
            SnapshotInput(
                **item.model_dump(exclude={"published_at"}),
                captured_at=now,
                published_at=_utc(item.published_at) if item.published_at else None,
                prev_we=last.weighted_engagement if last else None,
                prev_captured_at=_utc(last.captured_at) if last else None,
                median_we=cached.get(item.creator_key),
            )
        )
    floors = {p: _floor(p, niches.values(), defaults) for p in Platform}
    preliminary = score_batch(inputs, floors, history)
    missing = {
        r.creator_key for r in select_lazy_baseline_candidates(preliminary, known)
    } - cached.keys()
    for platform, _ in missing:
        stats[platform]["api_calls"] += 1
    medians, errors = await registry.fetch_baseline_medians(preliminary, known, cached)
    for (platform, uid), exc in errors.items():
        stats[platform]["errors"].append(f"baseline {uid}: {exc}")
    refreshed = medians.keys() - cached.keys()
    for key in refreshed:
        cache[key] = now, medians[key]
    if refreshed:
        existing = select(SeedCreator).where(
            tuple_(SeedCreator.platform, SeedCreator.creator_uid).in_(refreshed)
        )
        for seed in await db.scalars(existing):
            seed.median_we = medians[Platform(seed.platform), seed.creator_uid]
            seed.median_updated_at = now
    for row in inputs:
        row.median_we = medians.get(row.creator_key)

    scores = score_batch(inputs, floors, history)
    snapshots = []
    for score in scores:
        item, row = items[score.key], records[score.key]
        floor = _floor(
            item.platform, (niches[s] for s in item.niche_slugs if s in niches), defaults
        )
        score.outlier_score = compute_outlier(
            score.weighted_engagement, medians.get(item.creator_key), floor
        )
        snapshots.append(
            dict(
                content_pk_id=row.id,
                batch_id=batch_id,
                captured_at=now,
                likes=item.likes,
                comments=item.comments,
                collects=item.collects or 0,
                shares=item.shares,
                plays=item.plays,
                **score.model_dump(
                    include={
                        "weighted_engagement",
                        "delta_we_12h",
                        "velocity_per_hour",
                        "norm_velocity_score",
                        "outlier_score",
                    }
                ),
            )
        )
        row.latest_batch_id, row.latest_we = batch_id, score.weighted_engagement
        row.latest_velocity, row.latest_norm_score = (
            score.velocity_per_hour,
            score.norm_velocity_score,
        )
        row.latest_outlier = score.outlier_score
    if snapshots:
        insert = insert_for(db, snap)
        keys = ["content_pk_id", "batch_id"]
        await db.execute(
            insert.on_conflict_do_update(
                index_elements=keys,
                set_={k: insert.excluded[k] for k in snapshots[0] if k not in keys},
            ),
            snapshots,
            execution_options={"render_nulls": True},
        )
    return scores


async def _analyze(db, ai, scores, items, records, niches, rules, limit, now):
    pending = [s for s in scores if records[s.key].ai_analyzed_at is None]
    candidates = select_funnel_candidates(pending, limit)
    stats = {
        "cached": len(scores) - len(pending),
        "funnel_input": len(candidates),
        "analyzed": 0,
        "relevant": 0,
        "irrelevant": 0,
        "failed": 0,
    }
    if ai is None:
        stats["skipped_no_api_key"] = True
        return stats
    if not candidates:
        return stats
    results = await ai.analyze_batch(candidates, items, rules)
    links = []
    for key, result in results.items():
        row = records[key]
        row.ai_status = result.ai_status
        stats["analyzed"] += 1
        stats[result.ai_status] += 1
        if result.ai_status == AIStatus.FAILED:
            row.ai_analyzed_at = None
            continue
        row.ai_analyzed_at = result.ai_analyzed_at or now
        if result.ai_status == AIStatus.IRRELEVANT:
            row.ai_reject_reason = result.ai_reject_reason
            continue
        row.ai_reject_reason = None
        for field, value in result.stage2.model_dump().items():
            setattr(row, field, value)
        for slug in set(result.stage1.matched_niche_slugs):
            links.append(
                {
                    "content_pk_id": row.id,
                    "niche_id": niches[slug].id,
                    "match_source": "ai_reclassified",
                    "confidence": result.stage1.confidence,
                }
            )
    if links:
        insert = insert_for(db, ContentNiche)
        await db.execute(
            insert.on_conflict_do_update(
                index_elements=["content_pk_id", "niche_id"],
                set_={
                    "match_source": insert.excluded.match_source,
                    "confidence": insert.excluded.confidence,
                },
            ),
            links,
        )
    return stats


async def _promote(db, now, known, niches, defaults, cache):
    # A hit belongs to the time of its snapshot. An older post need not still be
    # on today's 72-hour board to contribute to the creator's 14-day history.
    rows = (
        await db.execute(
            select(Content, ContentSnapshot)
            .join(ContentSnapshot)
            .where(
                ContentSnapshot.captured_at.between(now - timedelta(days=14), now),
                Content.ai_status == AIStatus.RELEVANT,
                Content.source_type != SourceType.SEED,
            )
        )
    ).all()
    memberships = await _memberships(db, {row.id for row, _ in rows})
    observations = []
    hit_niches = defaultdict(set)
    nicknames = {}
    for row, snapshot in rows:
        slugs = memberships[row.id]
        slugs = [s for s in slugs if s in niches]
        floor = _floor(row.platform, (niches[s] for s in slugs), defaults)
        hit = _observation(
            row,
            _utc(snapshot.captured_at),
            snapshot.weighted_engagement,
            snapshot.velocity_per_hour,
            snapshot.outlier_score,
            slugs,
            floor,
        )
        if hit.trending_eligible or hit.outlier_eligible:
            observations.append(hit)
            nicknames[hit.creator_key] = row.creator_nickname
            hit_niches[hit.creator_key].update(
                niches[s].id
                for s in slugs
                if hit.weighted_engagement
                >= niches[s].platform_floor_we.get(row.platform, defaults[row.platform])
            )
    candidates = detect_dark_horse_candidates(observations, known, now, window_days=14, min_hits=2)
    values = []
    for key in candidates:
        updated_at, median_we = cache.get(key, (None, 0))
        for niche_id in sorted(hit_niches[key]):
            values.append(
                {
                    "platform": key[0],
                    "creator_uid": key[1],
                    "niche_id": niche_id,
                    "nickname": nicknames[key],
                    "median_we": median_we,
                    "median_updated_at": updated_at,
                    "status": "candidate",
                    "discovered_from": "auto_radar",
                }
            )
    if values:
        await db.execute(
            insert_for(db, SeedCreator).on_conflict_do_nothing(
                index_elements=["platform", "creator_uid", "niche_id"]
            ),
            values,
        )


async def _deliver(sessions, batch_id, config, sender):
    from app.api.contents import ranked_rows, read_cards

    async with sessions.begin() as db:

        async def load_digest(pk):
            batch = await db.get(CrawlBatch, pk, with_for_update=True)
            base = config.dashboard_base_url.rstrip("/") + "/?"
            dashboard = base + urlencode({"batch_id": pk})
            sections = []
            for niche in await db.scalars(select(Niche).where(Niche.is_active).order_by(Niche.id)):
                cards = await read_cards(db, ranked_rows(batch, niche=niche.slug).limit(3))
                sections.append(
                    DigestSection(
                        niche_slug=niche.slug,
                        niche_name=niche.name,
                        dashboard_niche_url=dashboard + "&" + urlencode({"niche": niche.slug}),
                        top_items=[card.model_dump() for card in cards],
                    )
                )
            payload = DigestPayload(
                batch_id=pk,
                batch_key=batch.batch_key,
                dashboard_url=dashboard,
                generated_at=datetime.now(UTC),
                digest_sent_at=batch.digest_sent_at,
                sections=sections,
            )
            payload.markdown_preview = render_markdown(payload)
            return payload

        async def mark_sent(pk, when):
            batch = await db.get(CrawlBatch, pk)
            batch.digest_sent_at = when
            await db.flush()

        if sender is None:
            await on_batch_complete(batch_id, config, load_digest=load_digest, mark_sent=mark_sent)
        else:
            payload = await load_digest(batch_id)
            if payload.digest_sent_at is None and await sender(payload, config):
                await mark_sent(batch_id, datetime.now(UTC))


@dataclass
class HalfDayPipeline:
    """Run with optional caller-owned adapters, AI, media storage and digest delivery.

    A custom sender receives (DigestPayload, EngineConfig) and returns true after delivery.
    """

    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings
    mock: bool | None = None
    registry: AdapterRegistry | None = None
    ai_pipeline: AIPipeline | None = None
    archiver: MediaArchiver | None = None
    hermes_sender: Callable[..., Awaitable[bool]] | None = None

    async def run(self, *, batch_id=None, batch_key=None, now=None) -> CrawlBatch:
        async with _batch_locks.setdefault(self.session_factory, asyncio.Lock()):
            run_now = _utc(now or datetime.now(UTC))
            started = monotonic()
            async with self.session_factory.begin() as db:
                pk = await _start_batch(
                    db, run_now, self.settings.scheduler_timezone, batch_id, batch_key
                )
            try:
                config = self.settings.to_engine_config()
                status = await self._process(pk, run_now, config)
            except (Exception, asyncio.CancelledError):
                async with self.session_factory.begin() as db:
                    batch = await db.get(CrawlBatch, pk)
                    batch.status = "failed"
                    batch.finished_at = run_now + timedelta(seconds=monotonic() - started)
                raise
            if status in ("success", "partial_failed") and config.hermes_enabled:
                try:
                    await _deliver(self.session_factory, pk, config, self.hermes_sender)
                except Exception:
                    logger.exception("Hermes delivery failed for batch %s", pk)
            async with self.session_factory() as db:
                return await db.get(CrawlBatch, pk)

    async def _process(self, pk, now, config):
        use_mock = self.settings.pipeline_mock_mode if self.mock is None else self.mock
        started = monotonic()
        async with AsyncExitStack() as stack:
            registry = self.registry
            if registry is None:
                registry = await stack.enter_async_context(AdapterRegistry(config, mock=use_mock))
            archiver, ai = self.archiver, self.ai_pipeline
            if archiver is None and not use_mock:
                archiver = MediaArchiver.from_config(
                    config, await stack.enter_async_context(httpx.AsyncClient())
                )
            if ai is None and config.llm_api_key:
                ai = AIPipeline(config, await stack.enter_async_context(httpx.AsyncClient()))

            owner = self.session_factory if self.registry is None else registry
            cache = _baseline_caches.setdefault(owner, {}).setdefault(use_mock, {})
            for key, (when, _) in list(cache.items()):
                if not now - WEEK <= when <= now:
                    del cache[key]
            # Read all platform inputs before launching tasks. No concurrent operations
            # share a mutable AsyncSession or hold a write transaction during collection.
            async with self.session_factory() as db:
                niches = {
                    n.slug: n
                    for n in await db.scalars(
                        select(Niche).where(Niche.is_active).order_by(Niche.id)
                    )
                }
                seeds = defaultdict(list)
                for seed in await db.scalars(
                    select(SeedCreator).where(SeedCreator.status == "active")
                ):
                    seeds[Platform(seed.platform), seed.creator_uid].append(seed)
                fresh = (
                    select(SeedCreator)
                    .where(
                        SeedCreator.median_we > 0,
                        SeedCreator.median_updated_at.between(now - WEEK, now),
                    )
                    .order_by(SeedCreator.median_updated_at)
                )
                for seed in await db.scalars(fresh):
                    key = Platform(seed.platform), seed.creator_uid
                    stamp = _utc(seed.median_updated_at)
                    if key not in cache or stamp >= cache[key][0]:
                        cache[key] = stamp, float(seed.median_we)
            known = set(seeds)
            rules = [
                NicheRuleConfig.model_validate(n, from_attributes=True) for n in niches.values()
            ]
            stats = {
                p: {
                    "fetched": 0,
                    "duration_ms": 0,
                    "duration_seconds": 0.0,
                    "api_calls": 0,
                    "errors": [],
                    "status": "success",
                }
                for p in Platform
            }
            counters = {}

            async def collect(p):
                adapter = registry.get(p)
                counters[p] = _call_counter(
                    adapter, self.registry is None and not use_mock, stats[p]
                )
                return await _crawl_platform(
                    self.session_factory,
                    adapter,
                    archiver,
                    p,
                    seeds,
                    niches,
                    config,
                    now,
                    stats[p],
                )

            results, errors = await run_isolated_tasks({p: collect(p) for p in Platform})
            for p, exc in errors.items():
                stats[p]["errors"].append(f"{type(exc).__name__}: {exc}")
                stats[p]["status"] = "failed"

            async with self.session_factory.begin() as db:
                items, records = {}, {}
                for platform, (posts, refreshed) in results.items():
                    for seed_id, value in refreshed.items():
                        seed = await db.get(SeedCreator, seed_id)
                        seed.median_we, seed.median_updated_at = value, now
                        cache[(platform, seed.creator_uid)] = now, value
                    records.update(await _store_contents(db, platform, posts, niches, now))
                    items.update((post.key, post) for post in posts.values())
                scores = await _score(
                    db,
                    pk,
                    now,
                    items,
                    records,
                    registry,
                    known,
                    cache,
                    niches,
                    config.platform_floor_we,
                    stats,
                )
                ai_stats = await _analyze(
                    db,
                    ai,
                    scores,
                    items,
                    records,
                    niches,
                    rules,
                    config.max_ai_items_per_batch,
                    now,
                )
                await _promote(db, now, known, niches, config.platform_floor_we, cache)
                for p, count in counters.items():
                    stats[p]["api_calls"] = count()
                if not results:
                    status = "failed"
                else:
                    status = "partial_failed" if errors else "success"
                batch = await db.get(CrawlBatch, pk)
                batch.status, batch.platform_stats, batch.ai_stats = status, stats, ai_stats
                batch.finished_at = now + timedelta(seconds=monotonic() - started)
            return status


async def run_half_day_batch(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    batch_id: int | None = None,
    batch_key: str | None = None,
    mock: bool | None = None,
    registry: AdapterRegistry | None = None,
    ai_pipeline: AIPipeline | None = None,
    archiver: MediaArchiver | None = None,
    hermes_sender: Callable[..., Awaitable[bool]] | None = None,
    now: datetime | None = None,
) -> CrawlBatch:
    pipeline = HalfDayPipeline(
        session_factory,
        settings,
        mock=mock,
        registry=registry,
        ai_pipeline=ai_pipeline,
        archiver=archiver,
        hermes_sender=hermes_sender,
    )
    return await pipeline.run(batch_id=batch_id, batch_key=batch_key, now=now)
