from datetime import UTC, datetime
from urllib.parse import urlencode

from fastapi import APIRouter
from sqlalchemy import select

from app.api.batches import recent_batches
from app.api.contents import EMPTY_HINT, ranked_rows, read_cards
from app.api.deps import Config, Db
from app.db.models import CrawlBatch, Niche
from app.schemas import DigestOut, DigestSection

router = APIRouter(tags=["digest"])


@router.get("/digest/latest")
async def latest_digest(db: Db, settings: Config) -> DigestOut:
    batch = await db.scalar(
        recent_batches().where(CrawlBatch.status.in_(["success", "partial_failed"])).limit(1)
    )
    base = settings.dashboard_public_url.rstrip("/") + "/"
    params = {"batch_id": batch.id} if batch else {}
    dashboard = base + ("?" + urlencode(params) if params else "")
    niches = (await db.scalars(select(Niche).where(Niche.is_active).order_by(Niche.id))).all()
    lines = [f"# 半日热点战报 · {batch.batch_key if batch else '暂无已完成批次'}"]
    sections = []
    for niche in niches:
        url = base + "?" + urlencode({**params, "niche": niche.slug})
        cards = await read_cards(db, ranked_rows(batch, niche=niche.slug).limit(3)) if batch else []
        sections.append(
            DigestSection(
                niche_slug=niche.slug,
                niche_name=niche.name,
                dashboard_niche_url=url,
                top_items=cards,
            )
        )
        lines.extend(["", f"## [{niche.name}]({url})", ""])
        for card in cards:
            title = card.title or card.content_id
            link = f"[{title}]({card.origin_url})" if card.origin_url else title
            kind = "图文" if card.content_type == "image_post" else "视频"
            lines.append(
                f"- {link}（{card.platform} · {kind}） 12h +{card.latest_delta_we_12h:g}，"
                f"黑马 {card.latest_outlier:g}×。{card.ai_summary or ''}"
            )
        if not cards:
            lines.append(EMPTY_HINT)
    lines.extend(["", f"[打开本期看板]({dashboard})"])
    return DigestOut(
        batch_id=batch.id if batch else None,
        batch_key=batch.batch_key if batch else None,
        generated_at=datetime.now(UTC),
        dashboard_url=dashboard,
        digest_sent_at=batch.digest_sent_at if batch else None,
        sections=sections,
        markdown_preview="\n".join(lines),
    )
