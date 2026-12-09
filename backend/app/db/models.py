import json
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.db.base import Base

JSON_DATA = JSON().with_variant(JSONB(), "postgresql")
BIG_ID = BigInteger().with_variant(Integer(), "sqlite")
TIMESTAMP = DateTime(timezone=True)
DEFAULT_FLOORS = {"douyin": 1500, "xiaohongshu": 400, "wechat_channels": 300, "tiktok": 2000}


def created_time():
    return mapped_column(TIMESTAMP, server_default=func.now())


def updated_time():
    return mapped_column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


def strict_id(key: str, value: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string")
    return value


class Niche(Base):
    __tablename__ = "niches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    positive_rules: Mapped[str] = mapped_column(Text)
    negative_rules: Mapped[str] = mapped_column(Text)
    platform_keywords: Mapped[dict] = mapped_column(JSON_DATA, server_default="{}")
    platform_floor_we: Mapped[dict] = mapped_column(
        JSON_DATA, server_default=json.dumps(DEFAULT_FLOORS)
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = created_time()
    updated_at: Mapped[datetime] = updated_time()


class SeedCreator(Base):
    __tablename__ = "seed_creators"
    __table_args__ = (
        UniqueConstraint("platform", "creator_uid", "niche_id"),
        Index("idx_seed_creators_lookup", "platform", "status", "niche_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    niche_id: Mapped[int] = mapped_column(ForeignKey("niches.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(32))
    creator_uid: Mapped[str] = mapped_column(String(128))
    nickname: Mapped[str | None] = mapped_column(String(128))
    avatar_oss_url: Mapped[str | None] = mapped_column(Text)
    profile_url: Mapped[str | None] = mapped_column(Text)
    follower_count: Mapped[int] = mapped_column(BigInteger, server_default="0")
    median_we: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    median_updated_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    status: Mapped[str] = mapped_column(String(24), server_default="active")
    discovered_from: Mapped[str] = mapped_column(String(32), server_default="manual")
    created_at: Mapped[datetime] = created_time()
    updated_at: Mapped[datetime] = updated_time()

    @validates("creator_uid")
    def validate_uid(self, key, value):
        return strict_id(key, value)


class CrawlBatch(Base):
    __tablename__ = "crawl_batches"

    id: Mapped[int] = mapped_column(BIG_ID, primary_key=True)
    batch_key: Mapped[str] = mapped_column(String(32), unique=True)
    scheduled_at: Mapped[datetime] = mapped_column(TIMESTAMP)
    started_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    finished_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    status: Mapped[str] = mapped_column(String(24), server_default="running")
    platform_stats: Mapped[dict] = mapped_column(JSON_DATA, server_default="{}")
    ai_stats: Mapped[dict] = mapped_column(JSON_DATA, server_default="{}")
    digest_sent_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)


class Content(Base):
    __tablename__ = "contents"

    id: Mapped[int] = mapped_column(BIG_ID, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32))
    content_id: Mapped[str] = mapped_column(String(128))
    content_type: Mapped[str] = mapped_column(String(24), server_default="video")
    creator_uid: Mapped[str] = mapped_column(String(128))
    creator_nickname: Mapped[str | None] = mapped_column(String(128))
    source_type: Mapped[str] = mapped_column(String(24))
    title: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    hashtags: Mapped[list] = mapped_column(JSON_DATA, server_default="[]")
    published_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    origin_url: Mapped[str | None] = mapped_column(Text)
    cover_oss_url: Mapped[str | None] = mapped_column(Text)
    media_oss_urls: Mapped[list] = mapped_column(JSON_DATA, server_default="[]")
    asr_transcript: Mapped[str | None] = mapped_column(Text)
    ai_status: Mapped[str] = mapped_column(String(24), server_default="pending")
    ai_reject_reason: Mapped[str | None] = mapped_column(Text)
    ai_product_type: Mapped[str | None] = mapped_column(String(100))
    ai_selling_points: Mapped[list] = mapped_column(JSON_DATA, server_default="[]")
    ai_visual_hook: Mapped[str | None] = mapped_column(Text)
    ai_target_scene: Mapped[str | None] = mapped_column(Text)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    ai_tags: Mapped[list] = mapped_column(JSON_DATA, server_default="[]")
    ai_analyzed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    latest_batch_id: Mapped[int | None] = mapped_column(BIG_ID, ForeignKey("crawl_batches.id"))
    latest_we: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    latest_velocity: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    latest_norm_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), server_default="0")
    latest_outlier: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")
    first_seen_at: Mapped[datetime] = created_time()
    updated_at: Mapped[datetime] = updated_time()

    __table_args__ = (
        UniqueConstraint("platform", "content_id"),
        Index(
            "idx_contents_board_main", "ai_status", published_at.desc(), latest_norm_score.desc()
        ),
        Index("idx_contents_platform_outlier", "platform", "ai_status", latest_outlier.desc()),
    )

    @validates("content_id", "creator_uid")
    def validate_ids(self, key, value):
        return strict_id(key, value)


class ContentNiche(Base):
    __tablename__ = "content_niches"
    __table_args__ = (Index("idx_content_niches_niche", "niche_id", "content_pk_id"),)

    content_pk_id: Mapped[int] = mapped_column(
        BIG_ID, ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True
    )
    niche_id: Mapped[int] = mapped_column(
        ForeignKey("niches.id", ondelete="CASCADE"), primary_key=True
    )
    match_source: Mapped[str] = mapped_column(String(24), server_default="crawl")
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 2), server_default="1.00")
    created_at: Mapped[datetime] = created_time()


class ContentSnapshot(Base):
    __tablename__ = "content_snapshots"

    id: Mapped[int] = mapped_column(BIG_ID, primary_key=True)
    content_pk_id: Mapped[int] = mapped_column(
        BIG_ID, ForeignKey("contents.id", ondelete="CASCADE")
    )
    batch_id: Mapped[int] = mapped_column(
        BIG_ID, ForeignKey("crawl_batches.id", ondelete="CASCADE")
    )
    captured_at: Mapped[datetime] = created_time()
    likes: Mapped[int] = mapped_column(BigInteger, server_default="0")
    comments: Mapped[int] = mapped_column(BigInteger, server_default="0")
    collects: Mapped[int] = mapped_column(BigInteger, server_default="0")
    shares: Mapped[int] = mapped_column(BigInteger, server_default="0")
    plays: Mapped[int | None] = mapped_column(BigInteger)
    weighted_engagement: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    delta_we_12h: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    velocity_per_hour: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    norm_velocity_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), server_default="0")
    outlier_score: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")

    __table_args__ = (
        UniqueConstraint("content_pk_id", "batch_id"),
        Index("idx_snapshots_batch", "batch_id", norm_velocity_score.desc()),
    )


class TeamAnnotation(Base):
    __tablename__ = "team_annotations"

    id: Mapped[int] = mapped_column(BIG_ID, primary_key=True)
    content_pk_id: Mapped[int] = mapped_column(
        BIG_ID, ForeignKey("contents.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[str] = mapped_column(String(24), server_default="new")
    assignee: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = updated_time()
