import asyncio
import io
import itertools
import re
import sqlite3
from contextlib import closing
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.db.models import (
    Base,
    Content,
    ContentNiche,
    ContentSnapshot,
    CrawlBatch,
    Niche,
    SeedCreator,
    TeamAnnotation,
)
from app.db.seed import seed_default_niches, seed_demo_data
from app.db.session import make_engine, make_session_factory

TABLES = {
    "niches",
    "seed_creators",
    "crawl_batches",
    "contents",
    "content_niches",
    "content_snapshots",
    "team_annotations",
}
INDEXES = {
    "idx_contents_board_main": (
        "contents",
        [("ai_status", 0), ("published_at", 1), ("latest_norm_score", 1)],
    ),
    "idx_contents_platform_outlier": (
        "contents",
        [("platform", 0), ("ai_status", 0), ("latest_outlier", 1)],
    ),
    "idx_content_niches_niche": ("content_niches", [("niche_id", 0), ("content_pk_id", 0)]),
    "idx_snapshots_batch": ("content_snapshots", [("batch_id", 0), ("norm_velocity_score", 1)]),
    "idx_seed_creators_lookup": (
        "seed_creators",
        [("platform", 0), ("status", 0), ("niche_id", 0)],
    ),
}


def check_schema(db):
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert {row[0] for row in tables} - {"alembic_version"} == TABLES
    indexes = db.execute(
        "SELECT name, tbl_name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
    )
    assert dict(indexes) == {key: spec[0] for key, spec in INDEXES.items()}
    for name, (_, columns) in INDEXES.items():
        info = db.execute(f'PRAGMA index_xinfo("{name}")').fetchall()
        assert [(row[2], row[3]) for row in info if row[5]] == columns
    for table, col in [
        ("contents", "content_id"),
        ("contents", "creator_uid"),
        ("seed_creators", "creator_uid"),
    ]:
        assert {r[1]: r[2] for r in db.execute(f'PRAGMA table_info("{table}")')}[
            col
        ] == "VARCHAR(128)"


def test_schema_upgrade_downgrade_and_model_indexes(migration_config, tmp_path):
    command.upgrade(migration_config, "head")
    with closing(sqlite3.connect(tmp_path / "radar.sqlite")) as db:
        check_schema(db)
    command.downgrade(migration_config, "base")
    with closing(sqlite3.connect(tmp_path / "radar.sqlite")) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [
            ("alembic_version",)
        ]
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with engine.connect() as conn:
            check_schema(conn.connection.driver_connection)
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect", ["postgresql+asyncpg", "sqlite+aiosqlite"])
def test_offline_ddl(migration_config, dialect):
    migration_config.cmd_opts.x = [f"database_url={dialect}://"]
    output = io.StringIO()
    migration_config.output_buffer = output
    command.upgrade(migration_config, "head", sql=True)
    sql = output.getvalue()
    assert set(re.findall(r"CREATE TABLE (\w+)", sql)) == TABLES | {"alembic_version"}
    assert set(re.findall(r"CREATE INDEX (\w+)", sql)) == set(INDEXES)
    if dialect == "postgresql+asyncpg":
        assert sql.count("id BIGSERIAL NOT NULL") == 4
        assert sql.count("id SERIAL NOT NULL") == 2
        assert "latest_batch_id BIGINT" in sql and sql.count(" JSONB ") == 8
        assert "captured_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in sql
        for field in ["likes", "comments", "collects", "shares", "plays", "follower_count"]:
            assert f"{field} BIGINT" in sql
    assert sql.count("creator_uid VARCHAR(128)") == 2 and "content_id VARCHAR(128)" in sql


async def test_foreign_keys_unique_constraints_and_string_ids(session):
    shared = await session.scalar(
        select(ContentNiche.content_pk_id)
        .group_by(ContentNiche.content_pk_id)
        .having(func.count() == 2)
    )
    assert shared is not None
    content = await session.scalar(
        select(Content).where(Content.content_id == "1928374655647382910")
    )
    assert content.creator_uid == "9827364512345678901"
    assert isinstance(content.content_id, str) and isinstance(content.creator_uid, str)
    assert int(content.content_id) > 2**53 - 1
    creator = await session.scalar(
        select(SeedCreator).where(SeedCreator.creator_uid == content.creator_uid)
    )
    assert creator.creator_uid == content.creator_uid
    assert await session.scalar(text("PRAGMA foreign_keys")) == 1
    duplicates = [
        Content(
            platform=content.platform,
            content_id=content.content_id,
            creator_uid=content.creator_uid,
            source_type="search",
        ),
        SeedCreator(
            platform=creator.platform, creator_uid=creator.creator_uid, niche_id=creator.niche_id
        ),
        ContentSnapshot(
            content_pk_id=content.id, batch_id=content.latest_batch_id, weighted_engagement=1
        ),
        ContentNiche(content_pk_id=content.id, niche_id=creator.niche_id),
    ]
    for duplicate in duplicates:
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(duplicate)
                await session.flush()
    with pytest.raises(TypeError):
        Content(content_id=1928374655647382910)
    with pytest.raises(TypeError):
        SeedCreator(creator_uid=12345)

    # Deleting one niche preserves shared content and its other membership.
    niche_id = await session.scalar(
        select(ContentNiche.niche_id).where(ContentNiche.content_pk_id == shared)
    )
    await session.execute(delete(Niche).where(Niche.id == niche_id))
    assert await session.scalar(
        select(ContentNiche.niche_id).where(ContentNiche.content_pk_id == shared)
    )
    assert (
        await session.scalar(select(SeedCreator.id).where(SeedCreator.niche_id == niche_id)) is None
    )
    old_batch = await session.scalar(select(CrawlBatch.id).order_by(CrawlBatch.scheduled_at))
    await session.execute(delete(CrawlBatch).where(CrawlBatch.id == old_batch))
    assert (
        await session.scalar(
            select(ContentSnapshot.id).where(ContentSnapshot.batch_id == old_batch)
        )
        is None
    )
    await session.execute(delete(Content).where(Content.id == shared))
    for model in (ContentNiche, ContentSnapshot, TeamAnnotation):
        assert (
            await session.scalar(select(model.content_pk_id).where(model.content_pk_id == shared))
            is None
        )


async def counts(session):
    return {
        table.name: await session.scalar(select(func.count()).select_from(table))
        for table in Base.metadata.sorted_tables
    }


async def test_seed_idempotence_and_demo_coverage(session, settings, tmp_path):
    before = await counts(session)
    niche = await session.scalar(select(Niche).where(Niche.slug == "jewelry"))
    niche.positive_rules = "运营自定义规则"
    await session.commit()
    for _ in range(2):
        await seed_default_niches(session)
        await seed_demo_data(session, settings.media_storage_dir)
        await session.commit()
    restored_media = tmp_path / "restored-volume"
    await seed_demo_data(session, restored_media)
    assert len(list((restored_media / "demo").glob("*.svg"))) == 4
    assert await counts(session) == before
    await session.refresh(niche)
    assert niche.positive_rules == "运营自定义规则"
    niches = (await session.scalars(select(Niche))).all()
    assert {n.slug for n in niches} == {"jewelry", "pet_non_food", "aroma"}
    floors = {"douyin": 1500, "xiaohongshu": 400, "wechat_channels": 300, "tiktok": 2000}
    assert all(
        n.platform_floor_we == floors and set(n.platform_keywords) == set(floors) for n in niches
    )
    negative = next(n.negative_rules for n in niches if n.slug == "pet_non_food")
    assert all(
        word in negative
        for word in [
            "猫粮",
            "狗粮",
            "主食罐头",
            "冻干",
            "零食",
            "肉条",
            "猫条",
            "化毛膏",
            "营养品",
            "纯萌宠日常",
            "医疗科普",
        ]
    )
    batches = (await session.scalars(select(CrawlBatch).order_by(CrawlBatch.scheduled_at))).all()
    assert len(batches) == 3
    assert all(
        b.scheduled_at - a.scheduled_at == timedelta(hours=12)
        for a, b in itertools.pairwise(batches)
    )
    contents = (await session.scalars(select(Content))).all()
    assert {c.platform for c in contents} == set(floors)
    assert 1 <= sum(c.ai_status == "irrelevant" for c in contents) <= 2
    for content in contents:
        assert (
            batches[-1].scheduled_at - timedelta(hours=72)
            <= content.published_at
            <= batches[0].scheduled_at
        )
        points = (
            await session.scalars(
                select(ContentSnapshot)
                .where(ContentSnapshot.content_pk_id == content.id)
                .order_by(ContentSnapshot.captured_at)
            )
        ).all()
        assert [p.batch_id for p in points] == [b.id for b in batches]
        assert all((p.plays is not None) == (content.platform == "tiktok") for p in points)
    assert set(await session.scalars(select(TeamAnnotation.status))) >= {
        "new",
        "reviewing",
        "selected",
        "produced",
    }
    assert set(await session.execute(select(SeedCreator.status, SeedCreator.discovered_from))) >= {
        ("active", "manual"),
        ("candidate", "auto_radar"),
    }


async def test_concurrent_startup_and_partial_database(migrated):
    engine = make_engine(migrated.database_url)
    sessions = make_session_factory(engine)

    async def seed():
        async with sessions.begin() as db:
            await seed_demo_data(db, migrated.media_storage_dir)

    try:
        await asyncio.gather(seed(), seed())
        async with sessions.begin() as db:
            initial = await counts(db)
            assert initial["crawl_batches"] == 3 and initial["contents"] > 0
            await db.execute(delete(Content))
        await seed()
        async with sessions() as db:
            result = await counts(db)
            assert result["contents"] == 0 and result["crawl_batches"] == 3
    finally:
        await engine.dispose()
