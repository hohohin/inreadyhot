from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Query, Request
from sqlalchemy import select

from app.api.auth import User
from app.api.deps import Config, Db
from app.db.models import CrawlBatch
from app.schemas import BatchList, BatchTrigger
from app.services.pipeline import run_half_day_batch

router = APIRouter(prefix="/batches", tags=["batches"])


def recent_batches():
    return select(CrawlBatch).order_by(CrawlBatch.scheduled_at.desc(), CrawlBatch.id.desc())


@router.get("")
async def list_batches(db: Db, limit: int = Query(28, ge=1)) -> BatchList:
    items = (await db.scalars(recent_batches().limit(limit))).all()
    return BatchList(items=items, latest_batch_id=items[0].id if items else None)


@router.post("/trigger", status_code=202)
async def trigger_batch(
    request: Request, background_tasks: BackgroundTasks, db: Db, settings: Config, user: User
) -> BatchTrigger:
    now = datetime.now(UTC)
    batch = CrawlBatch(batch_key=uuid4().hex, scheduled_at=now, started_at=now, status="running")
    db.add(batch)
    await db.commit()
    if settings.pipeline_mock_mode or settings.tikhub_api_key:
        runner = getattr(request.app.state, "pipeline_runner", run_half_day_batch)
        background_tasks.add_task(
            runner, request.app.state.session_factory, settings, batch_id=batch.id
        )
    return BatchTrigger(batch_id=batch.id, batch_key=batch.batch_key, status=batch.status)
