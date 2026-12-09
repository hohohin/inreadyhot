import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.engine import DigestPayload, EngineConfig
from app.services.hermes_hook import on_batch_complete, render_markdown

NOW = datetime(2026, 12, 9, 8, tzinfo=UTC)
URL = "https://hermes.test:8644/webhook/trend-radar"


def card(i):
    return {
        "id": i,
        "platform": "xiaohongshu",
        "content_id": 1928374655647382910 + i,
        "creator_uid": "0000001",
        "content_type": "image_post",
        "title": f"首饰款式 {i}",
        "latest_delta_we_12h": 120 + i,
        "latest_outlier": 3.5,
        "ai_summary": "展示珍珠的光泽",
        "origin_url": f"https://post.test/{i}",
        "latest_norm_score": 88,
        "annotation": {"status": "selected", "assignee": "运营"},
    }


def payload(**changes):
    data = {
        "batch_id": 42,
        "batch_key": "2026-12-09_08",
        "generated_at": NOW,
        "digest_sent_at": None,
        "dashboard_url": "https://board.test/?batch_id=42",
        "markdown_preview": "API 预览",
        "sections": [
            {
                "niche_slug": "jewelry",
                "niche_name": "首饰",
                "dashboard_niche_url": "https://board.test/?batch_id=42&niche=jewelry",
                "top_items": [card(i) for i in range(4)],
            }
        ],
    }
    return DigestPayload(**{**data, **changes})


def webhook(**changes):
    return EngineConfig(
        **{
            "hermes_enabled": True,
            "hermes_mode": "webhook",
            "hermes_webhook_secret": "专用签名密钥",
            "hermes_webhook_url": URL,
            **changes,
        }
    )


def test_markdown_three_sections_top_three_empty_hints_and_deep_links():
    text = render_markdown(payload())
    assert text.count("## ") == 3
    assert text.index("首饰") < text.index("香薰") < text.index("宠物用品(非食品)")
    assert text.count("本半日该领域无明显起量内容。") == 2
    assert text.count("展示珍珠的光泽") == 3 and "首饰款式 3" not in text
    assert "小红书 · 图文" in text and "12h +122，黑马 3.5×" in text
    assert (
        "https://post.test/0" in text
        and "https://board.test/?batch_id=42&niche=jewelry" in text
    )
    assert text.endswith("[打开本期看板](https://board.test/?batch_id=42)")


@pytest.mark.asyncio
async def test_disabled_already_sent_empty_batch_skip_all_io(respx_mock, monkeypatch):
    cli = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", cli)
    load, save = AsyncMock(), AsyncMock()
    assert not await on_batch_complete(
        42, EngineConfig(), load_digest=load, mark_sent=save
    )
    assert not await on_batch_complete(
        payload(digest_sent_at=NOW), webhook(), load_digest=load, mark_sent=save
    )
    assert not await on_batch_complete(
        payload(batch_id=None, batch_key=None), webhook()
    )
    load.assert_not_called()
    save.assert_not_called()
    cli.assert_not_called()
    assert not respx_mock.calls


@pytest.mark.asyncio
async def test_webhook_exact_bytes_backend_card_fields_and_idempotence(respx_mock):
    route = respx_mock.post(URL).mock(return_value=httpx.Response(204))
    digest = payload()
    save = AsyncMock()
    async with httpx.AsyncClient(trust_env=False) as client:
        results = await asyncio.gather(
            *(
                on_batch_complete(digest, webhook(), client=client, mark_sent=save)
                for _ in range(3)
            )
        )
        assert not client.is_closed
    assert sorted(results) == [False, False, True] and route.call_count == 1
    req = route.calls[0].request
    expected = hmac.new(
        "专用签名密钥".encode(), req.content, hashlib.sha256
    ).hexdigest()
    assert req.headers["X-Signature-256"] == "sha256=" + expected
    wire = json.loads(req.content)
    assert wire["digest_sent_at"] is None and wire[
        "markdown_preview"
    ] == render_markdown(digest)
    sent_card = wire["sections"][0]["top_items"][0]
    assert sent_card == {**card(0), "content_id": "1928374655647382910"}
    assert digest.digest_sent_at is not None
    save.assert_awaited_once_with(42, digest.digest_sent_at)


@pytest.mark.asyncio
async def test_competing_batch_id_callbacks_reload_persisted_marker(respx_mock):
    route = respx_mock.post(URL).mock(return_value=httpx.Response(200))
    stored = payload().model_dump(mode="json")

    async def load(batch_id):
        assert batch_id == stored["batch_id"]
        return DigestPayload(**stored)

    async def save(batch_id, timestamp):
        assert batch_id == stored["batch_id"]
        stored["digest_sent_at"] = timestamp.isoformat()

    async with httpx.AsyncClient(trust_env=False) as client:

        async def run():
            return await on_batch_complete(
                42, webhook(), load_digest=load, mark_sent=save, client=client
            )

        assert sorted(await asyncio.gather(run(), run())) == [False, True]
        assert not await run()
    assert route.call_count == 1 and stored["digest_sent_at"]


@pytest.mark.asyncio
async def test_webhook_failure_leaves_batch_retryable(respx_mock):
    route = respx_mock.post(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200)]
    )
    digest = payload()
    saved = AsyncMock()
    with pytest.raises(httpx.HTTPStatusError):
        await on_batch_complete(digest, webhook(), mark_sent=saved)
    assert digest.digest_sent_at is None
    saved.assert_not_awaited()
    assert await on_batch_complete(digest, webhook(), mark_sent=saved)
    assert saved.await_count == 1 and route.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [0, 1])
async def test_cli_argv_utf8_stdin_and_delivery_status(monkeypatch, code):
    process = Mock(
        returncode=code, communicate=AsyncMock(return_value=(b"", b"failure"))
    )
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    channel = "telegram:team"
    config = EngineConfig(
        hermes_enabled=True, hermes_mode="cli", hermes_target_channel=channel
    )
    digest = payload()
    if code:
        with pytest.raises(RuntimeError, match="Hermes CLI failed"):
            await on_batch_complete(digest, config)
        assert digest.digest_sent_at is None
    else:
        assert await on_batch_complete(digest, config)
        assert not await on_batch_complete(digest, config)
    assert spawn.await_args.args == ("hermes", "send", "--to", channel)
    assert spawn.await_args.kwargs["stdin"] == asyncio.subprocess.PIPE
    process.communicate.assert_awaited_once_with(render_markdown(digest).encode())


@pytest.mark.asyncio
async def test_missing_channel_config_fails_before_delivery(respx_mock, monkeypatch):
    spawn = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    with pytest.raises(ValueError, match="HERMES_TARGET_CHANNEL"):
        await on_batch_complete(payload(), EngineConfig(hermes_enabled=True))
    with pytest.raises(ValueError, match="HERMES_WEBHOOK_SECRET"):
        await on_batch_complete(payload(), webhook(hermes_webhook_secret=""))
    spawn.assert_not_awaited()
    assert not respx_mock.calls
