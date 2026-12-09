from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import BigInteger, String, and_, case, cast, func, or_, select

from app.api.auth import User
from app.api.batches import recent_batches
from app.api.deps import Db
from app.db.models import (
    DEFAULT_FLOORS,
    Content,
    ContentNiche,
    ContentSnapshot,
    CrawlBatch,
    Niche,
    TeamAnnotation,
)
from app.db.writes import insert_for
from app.schemas import (
    AnnotationOut,
    AnnotationPatch,
    BoardType,
    ContentCard,
    ContentDetail,
    ContentList,
)

router = APIRouter(prefix="/contents", tags=["contents"])
EMPTY_HINT = "本半日该领域无明显起量内容"
WE = func.coalesce(ContentSnapshot.weighted_engagement, Content.latest_we)
VELOCITY = func.coalesce(ContentSnapshot.velocity_per_hour, Content.latest_velocity)
NORM = func.coalesce(ContentSnapshot.norm_velocity_score, Content.latest_norm_score)
OUTLIER = func.coalesce(ContentSnapshot.outlier_score, Content.latest_outlier)


def card_rows(batch_id: int | None):
    snapshot_batch = Content.latest_batch_id if batch_id is None else batch_id
    return (
        select(
            Content.id,
            Content.platform,
            Content.content_id,
            Content.content_type,
            Content.creator_uid,
            Content.creator_nickname,
            Content.source_type,
            Content.title,
            Content.published_at,
            Content.origin_url,
            Content.cover_oss_url,
            Content.media_oss_urls,
            Content.ai_status,
            Content.ai_product_type,
            Content.ai_selling_points,
            Content.ai_summary,
            Content.ai_tags,
            WE.label("latest_we"),
            VELOCITY.label("latest_velocity"),
            NORM.label("latest_norm_score"),
            OUTLIER.label("latest_outlier"),
            func.coalesce(ContentSnapshot.delta_we_12h, 0).label("latest_delta_we_12h"),
            ContentSnapshot.plays.label("latest_plays"),
            TeamAnnotation,
        )
        .select_from(Content)
        .outerjoin(
            ContentSnapshot,
            and_(
                ContentSnapshot.content_pk_id == Content.id,
                ContentSnapshot.batch_id == snapshot_batch,
            ),
        )
        .outerjoin(TeamAnnotation, TeamAnnotation.content_pk_id == Content.id)
    )


def split_values(values: list[str]) -> list[str]:
    return list(
        dict.fromkeys(part.strip() for value in values for part in value.split(",") if part.strip())
    )


def ranked_rows(
    batch: CrawlBatch | None,
    *,
    niche: str | None = None,
    platforms: list[str] | None = None,
    content_type: str | None = None,
    board_type: BoardType = "trending",
    team_status: str | None = None,
    explicit_board: bool = False,
    assignee: str | None = None,
    q: str | None = None,
    ai_status: str = "relevant",
):
    stmt = card_rows(batch.id if batch else None)
    if batch is not None:
        # Only members of this batch qualify. A new, still-empty batch must stay empty.
        stmt = stmt.where(or_(ContentSnapshot.id.is_not(None), Content.latest_batch_id == batch.id))
    if ai_status != "all":
        stmt = stmt.where(Content.ai_status == ai_status)
    memberships = (
        select(ContentNiche.niche_id)
        .join(Niche, Niche.id == ContentNiche.niche_id)
        .where(ContentNiche.content_pk_id == Content.id)
        .correlate(Content)
    )
    if niche:
        memberships = memberships.where(Niche.slug == niche)
        stmt = stmt.where(memberships.exists())
    if platforms:
        stmt = stmt.where(Content.platform.in_(platforms))
    if content_type:
        stmt = stmt.where(Content.content_type == content_type)
    if assignee:
        stmt = stmt.where(TeamAnnotation.assignee == assignee)
    if q:
        stmt = stmt.where(
            or_(
                *(
                    col.icontains(q, autoescape=True)
                    for col in (
                        Content.title,
                        Content.body_text,
                        Content.creator_nickname,
                        Content.ai_product_type,
                        Content.ai_summary,
                    )
                )
            )
        )
    if team_status is None:
        reference_time = batch.scheduled_at if batch else datetime.now(UTC)
        stmt = stmt.where(Content.published_at >= reference_time - timedelta(hours=72))
    else:
        stmt = stmt.where(
            func.coalesce(TeamAnnotation.status, "new").in_(split_values([team_status]))
        )
    if team_status is None or explicit_board:
        platform_default = case(DEFAULT_FLOORS, value=Content.platform, else_=0)
        # PostgreSQL JSONB and SQLite JSON both support ->> with a column as the key.
        configured = cast(
            Niche.platform_floor_we.op("->>", return_type=String())(Content.platform), BigInteger
        )
        floor = memberships.with_only_columns(func.min(func.coalesce(configured, platform_default)))
        stmt = stmt.where(WE >= func.coalesce(floor.scalar_subquery(), platform_default))
    if board_type == "outlier":
        stmt = stmt.where(OUTLIER >= 3)
        sort_score = OUTLIER
    elif platforms and len(platforms) == 1:
        sort_score = VELOCITY
    else:
        sort_score = NORM
    return stmt.order_by(sort_score.desc(), Content.id.desc())


async def read_cards(db, stmt) -> list[ContentCard]:
    rows = (await db.execute(stmt)).mappings().all()
    if not rows:
        return []
    memberships = await db.execute(
        select(ContentNiche.content_pk_id, Niche.slug)
        .join(Niche)
        .where(ContentNiche.content_pk_id.in_([row["id"] for row in rows]))
        .order_by(Niche.slug)
    )
    slugs = defaultdict(list)
    for content_pk_id, slug in memberships:
        slugs[content_pk_id].append(slug)
    return [
        ContentCard(
            **row,
            niche_slugs=slugs[row["id"]],
            media_count=len(row["media_oss_urls"]),
            annotation=row[TeamAnnotation] or AnnotationOut(),
        )
        for row in rows
    ]


@router.get("")
async def list_contents(
    request: Request,
    db: Db,
    batch_id: int | None = None,
    niche: str | None = None,
    platforms: Annotated[list[str] | None, Query()] = None,
    content_type: str | None = None,
    board_type: BoardType = "trending",
    team_status: str | None = None,
    assignee: str | None = None,
    q: str | None = None,
    ai_status: str = "relevant",
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=100),
) -> ContentList:
    batch = None
    if batch_id is not None:
        batch = await db.get(CrawlBatch, batch_id)
        if batch is None:
            return ContentList(
                items=[],
                total=0,
                batch_id=batch_id,
                page=page,
                page_size=page_size,
                empty_hint=EMPTY_HINT,
            )
    elif team_status is None:
        batch = await db.scalar(recent_batches().limit(1))
    stmt = ranked_rows(
        batch,
        niche=niche,
        platforms=split_values(platforms or []),
        content_type=content_type,
        board_type=board_type,
        team_status=team_status,
        explicit_board="board_type" in request.query_params,
        assignee=assignee,
        q=q,
        ai_status=ai_status,
    )
    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    offset = (page - 1) * page_size
    items = await read_cards(db, stmt.limit(page_size).offset(offset)) if offset < total else []
    return ContentList(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        batch_id=batch.id if batch else None,
        empty_hint=None if total else EMPTY_HINT,
    )


@router.get("/{id}")
async def content_detail(id: int, db: Db) -> ContentDetail:
    cards = await read_cards(db, card_rows(None).where(Content.id == id))
    if not cards:
        raise HTTPException(404, "内容不存在")
    detail = (
        (
            await db.execute(
                select(
                    Content.body_text,
                    Content.hashtags,
                    Content.media_oss_urls,
                    Content.asr_transcript,
                    Content.ai_reject_reason,
                    Content.ai_visual_hook,
                    Content.ai_target_scene,
                    Content.ai_analyzed_at,
                ).where(Content.id == id)
            )
        )
        .mappings()
        .one()
    )
    points = (
        (
            await db.execute(
                select(*ContentSnapshot.__table__.columns, CrawlBatch.batch_key)
                .join(CrawlBatch)
                .where(ContentSnapshot.content_pk_id == id)
                .order_by(ContentSnapshot.captured_at, ContentSnapshot.batch_id)
            )
        )
        .mappings()
        .all()
    )
    return ContentDetail(**cards[0].model_dump(), **detail, snapshots=points)


@router.patch("/{id}/annotation")
async def update_annotation(id: int, payload: AnnotationPatch, db: Db, user: User) -> AnnotationOut:
    if await db.get(Content, id) is None:
        raise HTTPException(404, "内容不存在")
    changes = dict(
        **payload.model_dump(exclude_unset=True),
        updated_by=user.username,
        updated_at=datetime.now(UTC),
    )
    stmt = insert_for(db, TeamAnnotation).values(content_pk_id=id, **changes)
    stmt = stmt.on_conflict_do_update(index_elements=["content_pk_id"], set_=changes)
    annotation = (await db.scalars(stmt.returning(TeamAnnotation))).one()
    await db.commit()
    return AnnotationOut.model_validate(annotation)
