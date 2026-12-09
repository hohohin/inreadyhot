import asyncio
import hashlib
import hmac
import re
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from weakref import WeakValueDictionary

import httpx

from app.engine import ContentType, DigestPayload, EngineConfig, Platform

NICHES = {"jewelry": "首饰", "aroma": "香薰", "pet_non_food": "宠物用品(非食品)"}
PLATFORMS = {
    Platform.DOUYIN: "抖音",
    Platform.XIAOHONGSHU: "小红书",
    Platform.WECHAT_CHANNELS: "微信视频号",
    Platform.TIKTOK: "TikTok",
}
_batch_locks = WeakValueDictionary()


def _label(text):
    return re.sub(r"([\\\[\]*_`<>])", r"\\\1", " ".join(text.splitlines()))


def _link(label, url):
    if url and url.startswith(("https://", "http://")):
        url = url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
        return f"[{label}]({url})"
    return label


def render_markdown(payload: DigestPayload) -> str:
    sections = {s.niche_slug: s for s in payload.sections}
    lines = [f"# 半日热点战报 · {_label(payload.batch_key or '暂无已完成批次')}"]
    for slug, name in NICHES.items():
        section = sections.get(slug)
        lines.extend(
            [
                "",
                "## " + _link(name, section.dashboard_niche_url if section else None),
                "",
            ]
        )
        if not section or not section.top_items:
            lines.append("本半日该领域无明显起量内容。")
            continue
        for item in section.top_items[:3]:
            title = _label(item.title or item.content_id)
            kind = "图文" if item.content_type == ContentType.IMAGE_POST else "视频"
            lines.append(
                f"- {_link(title, item.origin_url)}（{PLATFORMS[item.platform]} · {kind}）"
                f" 12h +{item.latest_delta_we_12h:g}，黑马 {item.latest_outlier:g}×。"
                f"{_label(item.ai_summary or '')}"
            )
    lines.extend(["", _link("打开本期看板", payload.dashboard_url)])
    return "\n".join(lines)


async def _send_cli(channel: str, markdown: str):
    if not channel.strip():
        raise ValueError("HERMES_TARGET_CHANNEL is required")
    process = await asyncio.create_subprocess_exec(
        "hermes",
        "send",
        "--to",
        channel,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(
            process.communicate(markdown.encode("utf-8")), 60
        )
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode:
        raise RuntimeError(
            f"Hermes CLI failed ({process.returncode}): {stderr.decode(errors='replace')[:250]}"
        )


async def on_batch_complete(
    batch: DigestPayload | int,
    config: EngineConfig,
    *,
    client: httpx.AsyncClient | None = None,
    load_digest: Callable[[int], Awaitable[DigestPayload]] | None = None,
    mark_sent: Callable[[int, datetime], Awaitable[None]] | None = None,
) -> bool:
    """True after delivery. DB workers can inject a row-locking loader and timestamp writer
    in the same transaction. The payload alone also supports repeated calls in memory.
    """
    if not config.hermes_enabled:
        return False
    batch_id = batch.batch_id if isinstance(batch, DigestPayload) else batch
    if batch_id is None or (
        isinstance(batch, DigestPayload) and batch.digest_sent_at is not None
    ):
        return False
    if isinstance(batch, int) and not (load_digest and mark_sent):
        raise ValueError("A batch ID requires load_digest and mark_sent")
    lock = _batch_locks.setdefault(batch_id, asyncio.Lock())
    async with lock:
        payload = await load_digest(batch_id) if load_digest else batch
        if payload.batch_id != batch_id:
            raise ValueError("Digest loader returned a different batch")
        if payload.digest_sent_at is not None:
            return False
        markdown = render_markdown(payload)
        if config.hermes_mode == "cli":
            await _send_cli(config.hermes_target_channel, markdown)
        else:
            if not config.hermes_webhook_secret:
                raise ValueError("HERMES_WEBHOOK_SECRET is required")
            body = (
                payload.model_copy(update={"markdown_preview": markdown})
                .model_dump_json()
                .encode("utf-8")
            )
            signature = hmac.new(
                config.hermes_webhook_secret.encode(), body, hashlib.sha256
            ).hexdigest()
            async with (
                nullcontext(client) if client is not None else httpx.AsyncClient()
            ) as http:
                response = await http.post(
                    config.hermes_webhook_url,
                    content=body,
                    timeout=30,
                    headers={
                        "Content-Type": "application/json",
                        "X-Signature-256": "sha256=" + signature,
                    },
                )
                response.raise_for_status()
        sent_at = datetime.now(UTC)
        payload.digest_sent_at = sent_at
        if isinstance(batch, DigestPayload):
            batch.digest_sent_at = sent_at
        if mark_sent:
            await mark_sent(batch_id, sent_at)
        return True
