from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.auth import User
from app.api.deps import Db
from app.db.models import CrawlBatch
from app.schemas import BatchList, BatchTrigger

router = APIRouter(prefix="/batches", tags=["batches"])


def recent_batches():
    return select(CrawlBatch).order_by(CrawlBatch.scheduled_at.desc(), CrawlBatch.id.desc())


@router.get("")
async def list_batches(db: Db, limit: int = Query(28, ge=1)) -> BatchList:
    items = (await db.scalars(recent_batches().limit(limit))).all()
    return BatchList(items=items, latest_batch_id=items[0].id if items else None)


@router.post("/trigger", status_code=202)
async def trigger_batch(db: Db, user: User) -> BatchTrigger:
    now = datetime.now(UTC)
    batch = CrawlBatch(batch_key=uuid4().hex, scheduled_at=now, started_at=now, status="running")
    db.add(batch)
    await db.commit()
    return BatchTrigger(batch_id=batch.id, batch_key=batch.batch_key, status=batch.status)
