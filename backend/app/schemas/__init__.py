from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictStr, model_validator


def utc_time(value: datetime) -> datetime:
    # SQLite stores UTC without an offset. The API always includes it.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


Timestamp = Annotated[datetime, AfterValidator(utc_time)]
Platform = Literal["douyin", "xiaohongshu", "wechat_channels", "tiktok"]
AnnotationStatus = Literal["new", "reviewing", "selected", "produced", "ignored"]
CreatorStatus = Literal["active", "candidate", "paused"]
Count = Annotated[int, Field(ge=0, le=2**63 - 1)]
Score = Annotated[float, Field(ge=0, le=999999999999.99, allow_inf_nan=False)]
BoardType = Literal["trending", "outlier"]


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Login(BaseModel):
    username: str
    password: str = Field(repr=False)


class UserOut(Output):
    username: str
    display_name: str
    role: str


class LoginOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


class BatchSummary(Output):
    id: int
    batch_key: str
    scheduled_at: Timestamp
    started_at: Timestamp | None
    finished_at: Timestamp | None
    status: str
    platform_stats: dict[str, Any]
    ai_stats: dict[str, Any]
    digest_sent_at: Timestamp | None


class BatchList(BaseModel):
    items: list[BatchSummary]
    latest_batch_id: int | None


class BatchTrigger(BaseModel):
    batch_id: int
    batch_key: str
    status: str


class AnnotationPatch(BaseModel):
    status: AnnotationStatus
    assignee: str | None = Field(default=None, max_length=64)
    note: str | None = None


class AnnotationOut(Output):
    status: AnnotationStatus = "new"
    assignee: str | None = None
    note: str | None = None
    updated_by: str | None = None
    updated_at: Timestamp | None = None


class ContentCard(Output):
    id: int
    platform: str
    content_id: StrictStr
    content_type: str
    creator_uid: StrictStr
    creator_nickname: str | None
    source_type: str
    title: str | None
    published_at: Timestamp | None
    origin_url: str | None
    cover_oss_url: str | None
    media_count: int
    niche_slugs: list[str]
    ai_status: str
    ai_product_type: str | None
    ai_selling_points: list[str]
    ai_summary: str | None
    ai_tags: list[str]
    latest_we: float
    latest_delta_we_12h: float
    latest_velocity: float
    latest_norm_score: float
    latest_outlier: float
    latest_plays: int | None
    annotation: AnnotationOut


class ContentList(BaseModel):
    items: list[ContentCard]
    total: int
    page: int
    page_size: int
    batch_id: int | None
    empty_hint: str | None


class SnapshotPoint(Output):
    batch_id: int
    batch_key: str
    captured_at: Timestamp
    likes: int
    comments: int
    collects: int
    shares: int
    plays: int | None
    weighted_engagement: float
    delta_we_12h: float
    velocity_per_hour: float
    norm_velocity_score: float
    outlier_score: float


class ContentDetail(ContentCard):
    body_text: str | None
    hashtags: list[str]
    media_oss_urls: list[str]
    asr_transcript: str | None
    ai_reject_reason: str | None
    ai_visual_hook: str | None
    ai_target_scene: str | None
    ai_analyzed_at: Timestamp | None
    snapshots: list[SnapshotPoint]


class CreatorCreate(BaseModel):
    niche_slug: str
    platform: Platform
    creator_uid: Annotated[StrictStr, Field(min_length=1, max_length=128)]
    nickname: str | None = Field(default=None, max_length=128)
    profile_url: str | None = None
    follower_count: Count = 0
    status: CreatorStatus = "active"


class CreatorPatch(BaseModel):
    status: CreatorStatus = "active"
    nickname: str | None = Field(default=None, max_length=128)
    follower_count: Count = 0
    median_we: Score = 0


class SeedCreatorOut(Output):
    id: int
    niche_id: int
    niche_slug: str
    platform: str
    creator_uid: StrictStr
    nickname: str | None
    avatar_oss_url: str | None
    profile_url: str | None
    follower_count: int
    median_we: float
    median_updated_at: Timestamp | None
    status: str
    discovered_from: str
    created_at: Timestamp
    updated_at: Timestamp


class CreatorList(BaseModel):
    items: list[SeedCreatorOut]
    total: int


class NichePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    positive_rules: str | None = None
    negative_rules: str | None = None
    platform_keywords: dict[Platform, list[str]] | None = None
    platform_floor_we: dict[Platform, Count] | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def provided_values_are_non_null(self):
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("垂类字段不能设为 null")
        return self


class NicheOut(Output):
    id: int
    slug: str
    name: str
    positive_rules: str
    negative_rules: str
    platform_keywords: dict[str, list[str]]
    platform_floor_we: dict[str, int]
    is_active: bool
    created_at: Timestamp
    updated_at: Timestamp


class NicheList(BaseModel):
    items: list[NicheOut]


class DigestSection(BaseModel):
    niche_slug: str
    niche_name: str
    dashboard_niche_url: str
    top_items: list[ContentCard]


class DigestOut(BaseModel):
    batch_id: int | None
    batch_key: str | None
    generated_at: Timestamp
    dashboard_url: str
    digest_sent_at: Timestamp | None
    sections: list[DigestSection]
    markdown_preview: str
