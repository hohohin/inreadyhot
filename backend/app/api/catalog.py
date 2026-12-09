from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.auth import User
from app.api.deps import Db
from app.db.models import Niche, SeedCreator
from app.db.writes import insert_for
from app.schemas import (
    CreatorCreate,
    CreatorList,
    CreatorPatch,
    NicheList,
    NicheOut,
    NichePatch,
    SeedCreatorOut,
)

router = APIRouter(tags=["catalog"])


async def find_niche(db, slug: str) -> Niche:
    niche = await db.scalar(select(Niche).where(Niche.slug == slug))
    if niche is None:
        raise HTTPException(404, "垂类不存在")
    return niche


@router.get("/niches")
async def list_niches(db: Db) -> NicheList:
    return NicheList(items=(await db.scalars(select(Niche).order_by(Niche.id))).all())


@router.get("/niches/{slug}")
async def get_niche(slug: str, db: Db) -> NicheOut:
    return NicheOut.model_validate(await find_niche(db, slug))


@router.patch("/niches/{slug}")
async def patch_niche(slug: str, payload: NichePatch, db: Db, user: User) -> NicheOut:
    niche = await find_niche(db, slug)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(niche, field, value)
    await db.commit()
    await db.refresh(niche)
    return NicheOut.model_validate(niche)


def creator_rows():
    return select(*SeedCreator.__table__.columns, Niche.slug.label("niche_slug")).join(
        Niche, Niche.id == SeedCreator.niche_id
    )


async def creator_out(db, creator_id: int) -> SeedCreatorOut:
    row = (await db.execute(creator_rows().where(SeedCreator.id == creator_id))).mappings().one()
    return SeedCreatorOut.model_validate(row)


@router.get("/creators")
async def list_creators(
    db: Db, platform: str | None = None, niche: str | None = None, status: str | None = None
) -> CreatorList:
    stmt = creator_rows().order_by(SeedCreator.id)
    for column, value in (
        (SeedCreator.platform, platform),
        (Niche.slug, niche),
        (SeedCreator.status, status),
    ):
        if value:
            stmt = stmt.where(column == value)
    rows = (await db.execute(stmt)).mappings().all()
    return CreatorList(items=rows, total=len(rows))


@router.post("/creators", status_code=201)
async def create_creator(payload: CreatorCreate, db: Db, user: User) -> SeedCreatorOut:
    niche = await find_niche(db, payload.niche_slug)
    stmt = (
        insert_for(db, SeedCreator)
        .values(niche_id=niche.id, **payload.model_dump(exclude={"niche_slug"}))
        .on_conflict_do_nothing(index_elements=["platform", "creator_uid", "niche_id"])
    )
    creator_id = await db.scalar(stmt.returning(SeedCreator.id))
    if creator_id is None:
        raise HTTPException(409, "该垂类已包含此平台的博主")
    await db.commit()
    return await creator_out(db, creator_id)


async def update_creator(db, creator_id: int, changes: dict) -> SeedCreatorOut:
    creator = await db.get(SeedCreator, creator_id)
    if creator is None:
        raise HTTPException(404, "博主不存在")
    for field, value in changes.items():
        setattr(creator, field, value)
    if "median_we" in changes:
        creator.median_updated_at = datetime.now(UTC)
    await db.commit()
    return await creator_out(db, creator_id)


@router.post("/creators/{id}/approve")
async def approve_creator(id: int, db: Db, user: User) -> SeedCreatorOut:
    return await update_creator(db, id, {"status": "active"})


@router.patch("/creators/{id}")
async def patch_creator(id: int, payload: CreatorPatch, db: Db, user: User) -> SeedCreatorOut:
    return await update_creator(db, id, payload.model_dump(exclude_unset=True))
