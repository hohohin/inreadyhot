"""Transport contracts shared by the crawler, scorer, AI worker and digest hook."""

import json
import os
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    PositiveFloat,
    model_validator,
)


class Platform(StrEnum):
    DOUYIN = "douyin"
    XIAOHONGSHU = "xiaohongshu"
    WECHAT_CHANNELS = "wechat_channels"
    TIKTOK = "tiktok"


class ContentType(StrEnum):
    VIDEO = "video"
    IMAGE_POST = "image_post"


class SourceType(StrEnum):
    SEED = "seed"
    SEARCH = "search"
    BILLBOARD = "billboard"


class AIStatus(StrEnum):
    PENDING = "pending"
    RELEVANT = "relevant"
    IRRELEVANT = "irrelevant"
    FAILED = "failed"


def strict_id(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value
    if type(value) is int:
        return str(value)
    raise ValueError("ID must be a nonblank string or a lossless integer")


Identifier = Annotated[
    str, BeforeValidator(strict_id), PlainSerializer(strict_id, return_type=str)
]


class DTO(BaseModel):
    model_config = ConfigDict(validate_assignment=True, allow_inf_nan=False)


class Identity(DTO):
    platform: Platform
    content_id: Identifier
    creator_uid: Identifier

    @property
    def key(self) -> tuple[Platform, str]:
        return self.platform, self.content_id

    @property
    def creator_key(self) -> tuple[Platform, str]:
        return self.platform, self.creator_uid


class Metrics(Identity):
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    collects: int | None = Field(default=None, ge=0)
    shares: int = Field(default=0, ge=0)
    plays: int | None = Field(default=None, ge=0)
    published_at: datetime | None = None


class Stage1Result(DTO):
    is_relevant: bool = Field(strict=True)
    matched_niche_slugs: list[str]
    reject_reason: str | None
    confidence: float = Field(ge=0, le=1)


class Stage2Result(DTO):
    ai_product_type: str
    ai_selling_points: list[str]
    ai_visual_hook: str
    ai_target_scene: str
    ai_summary: str
    ai_tags: list[str]


class AnalysisResult(DTO):
    ai_status: AIStatus = AIStatus.PENDING
    ai_analyzed_at: datetime | None = None
    ai_reject_reason: str | None = None
    stage1: Stage1Result | None = None
    stage2: Stage2Result | None = None

    @model_validator(mode="before")
    @classmethod
    def read_cached_breakdown(cls, data):
        # Dashboard storage flattens Stage 2 into columns on the content row.
        if (
            isinstance(data, dict)
            and data.get("ai_analyzed_at")
            and not data.get("stage2")
        ):
            fields = Stage2Result.model_fields
            if all(data.get(key) is not None for key in fields):
                return {**data, "stage2": {key: data[key] for key in fields}}
        return data


class NormalizedContent(Metrics, AnalysisResult):
    content_type: ContentType = ContentType.VIDEO
    creator_nickname: str | None = ""
    creator_avatar_url: str | None = None
    creator_follower_count: int = 0
    source_type: SourceType = SourceType.SEARCH
    niche_slugs: list[str] = Field(default_factory=list)
    title: str | None = ""
    body_text: str | None = ""
    hashtags: list[str] = Field(default_factory=list)
    origin_url: str | None = None
    cover_url: str | None = None
    media_urls: list[str] = Field(default_factory=list)
    cover_oss_url: str | None = None
    media_oss_urls: list[str] = Field(default_factory=list)
    raw_extra: dict[str, Any] = Field(default_factory=dict)


class CreatorPostSummary(Metrics):
    weighted_engagement: float


class SnapshotInput(Metrics):
    captured_at: datetime
    prev_we: float | None = None
    prev_captured_at: datetime | None = None
    median_we: float | None = None
    source_type: SourceType
    niche_slugs: list[str] = Field(default_factory=list)
    ai_status: AIStatus = AIStatus.PENDING


class ScoredItem(Identity):
    weighted_engagement: float
    delta_we_12h: float
    velocity_per_hour: float = Field(ge=0)
    norm_velocity_score: float = 0
    outlier_score: float
    trending_eligible: bool
    outlier_eligible: bool
    source_type: SourceType
    niche_slugs: list[str] = Field(default_factory=list)
    ai_status: AIStatus
    published_at: datetime | None
    captured_at: datetime


def default_floors() -> dict[Platform, float]:
    return {
        Platform.DOUYIN: 1500,
        Platform.XIAOHONGSHU: 400,
        Platform.WECHAT_CHANNELS: 300,
        Platform.TIKTOK: 2000,
    }


class NicheRuleConfig(DTO):
    slug: str
    name: str
    positive_rules: str | list[str]
    negative_rules: str | list[str]
    platform_floor_we: dict[Platform, PositiveFloat] = Field(
        default_factory=default_floors
    )


class DigestItem(DTO):
    # Forward the full backend ContentCard, including dashboard-only metadata.
    model_config = ConfigDict(extra="allow")
    platform: Platform
    content_id: Identifier
    creator_uid: Identifier
    content_type: ContentType
    title: str | None
    latest_delta_we_12h: float
    latest_outlier: float
    ai_summary: str | None = None
    origin_url: str | None = None


class DigestSection(DTO):
    niche_slug: str
    niche_name: str
    dashboard_niche_url: str
    top_items: list[DigestItem]


class DigestPayload(DTO):
    batch_id: int | None
    batch_key: str | None
    generated_at: datetime
    dashboard_url: str
    digest_sent_at: datetime | None = None
    sections: list[DigestSection]
    markdown_preview: str = ""


class EngineConfig(DTO):
    tikhub_api_key: str = Field(default="", repr=False)
    tikhub_base_url: str = "https://api.tikhub.dev"
    tiktok_provider: Literal["tikhub", "apify"] = "tikhub"
    apify_token: str = Field(default="", repr=False)
    apify_actor_id: str = "clockworks~tiktok-scraper"
    apify_search_actor_id: str = "epctex~tiktok-search-scraper"
    max_search_pages_per_keyword: int = Field(default=2, ge=0)
    daily_tikhub_call_cap: int = Field(default=1000, ge=0)
    max_ai_items_per_batch: int = Field(default=60, ge=0)
    platform_timeouts: dict[Platform, PositiveFloat] = Field(
        default_factory=lambda: dict.fromkeys(Platform, 30.0)
    )
    platform_floor_we: dict[Platform, PositiveFloat] = Field(
        default_factory=default_floors
    )
    llm_api_base: str = "https://api.openai.com/v1"
    llm_api_key: str = Field(default="", repr=False)
    stage1_model: str = "gpt-4o-mini"
    stage2_model: str = "gpt-4o"
    asr_enabled: bool = False
    asr_api_url: str = ""
    asr_api_key: str = Field(default="", repr=False)
    media_storage_dir: Path = Path("media")
    media_url_prefix: str = "/media"
    hermes_enabled: bool = False
    hermes_mode: Literal["cli", "webhook"] = "cli"
    hermes_target_channel: str = ""
    hermes_webhook_url: str = "http://hermes-gateway:8644/webhook/trend-radar"
    hermes_webhook_secret: str = Field(default="", repr=False)
    dashboard_base_url: str = "http://localhost:3000"

    @classmethod
    def from_env(cls) -> "EngineConfig":
        values = {
            name: os.environ[name.upper()]
            for name in cls.model_fields
            if name.upper() in os.environ
        }
        aliases = {
            "apify_token": "APIFY_API_TOKEN",
            "llm_api_key": "OPENAI_API_KEY",
            "llm_api_base": "OPENAI_BASE_URL",
            "stage1_model": "AI_FAST_MODEL",
            "stage2_model": "AI_STRONG_MODEL",
            "dashboard_base_url": "DASHBOARD_PUBLIC_URL",
        }
        for field, alias in aliases.items():
            if field not in values and os.environ.get(alias):
                values[field] = os.environ[alias]
        for name in ("platform_timeouts", "platform_floor_we"):
            if name in values:
                values[name] = {**getattr(cls(), name), **json.loads(values[name])}
        return cls.model_validate(values)
