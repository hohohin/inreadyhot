import json

import httpx
import pytest

from app.config import DEFAULT_CORS_ORIGINS, DEFAULT_USERS, Settings
from app.main import create_app


@pytest.mark.parametrize("raw_value", [None, "", "   ", "''", '""'])
def test_team_users_fallback_to_default(monkeypatch, raw_value):
    if raw_value is None:
        monkeypatch.delenv("TEAM_USERS_JSON", raising=False)
    else:
        monkeypatch.setenv("TEAM_USERS_JSON", raw_value)

    settings = Settings(_env_file=None)
    assert settings.team_users_json is None
    assert settings.team_users == DEFAULT_USERS


async def test_team_users_valid_json_replaces_defaults_and_allows_login(monkeypatch):
    users = [
        {
            "username": "lead",
            "password": "StrongPassword!123",
            "display_name": "主理人",
            "role": "admin",
        },
        {
            "username": "editor",
            "password": "EditorPassword!456",
            "display_name": "内容运营",
            "role": "member",
        },
    ]
    payload = json.dumps(users)

    for raw_value in (payload, f"'{payload}'"):
        monkeypatch.setenv("TEAM_USERS_JSON", raw_value)
        settings = Settings(_env_file=None)
        assert [u.username for u in settings.team_users] == ["lead", "editor"]

        app = create_app(settings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            ok = await client.post(
                "/api/v1/auth/login",
                json={"username": "lead", "password": "StrongPassword!123"},
            )
            assert ok.status_code == 200
            assert ok.json()["user"] == {
                "username": "lead",
                "display_name": "主理人",
                "role": "admin",
            }
            default_admin = await client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "admin123"},
            )
            assert default_admin.status_code == 401


@pytest.mark.parametrize(
    "invalid_value",
    [
        "not-json",
        '{"username": "admin", "password": "SuperSecretValue!999"}',
        '[{"username": "admin", "password": "SuperSecretValue!999", "role": "owner"}]',
    ],
)
def test_team_users_invalid_json_raises_clear_chinese_hint_without_secret(
    monkeypatch, invalid_value
):
    monkeypatch.setenv("TEAM_USERS_JSON", invalid_value)
    with pytest.raises(ValueError) as exc_info:
        Settings(_env_file=None)

    message = str(exc_info.value)
    assert "TEAM_USERS_JSON" in message
    assert "JSON 数组" in message
    assert "SuperSecretValue!999" not in message


def test_team_users_duplicate_usernames_raise(monkeypatch):
    duplicate = json.dumps(
        [
            {"username": "ops", "password": "pw1", "display_name": "A", "role": "admin"},
            {"username": "ops", "password": "pw2", "display_name": "B", "role": "member"},
        ]
    )
    monkeypatch.setenv("TEAM_USERS_JSON", duplicate)
    with pytest.raises(ValueError, match="重复的用户名"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        (None, DEFAULT_CORS_ORIGINS),
        ("", DEFAULT_CORS_ORIGINS),
        ("   ", DEFAULT_CORS_ORIGINS),
        ("''", DEFAULT_CORS_ORIGINS),
        ('""', DEFAULT_CORS_ORIGINS),
        (
            '["http://localhost:3000","http://127.0.0.1:3000"]',
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        ),
        (
            '\'["http://localhost:3000","http://127.0.0.1:3000"]\'',
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        ),
        (
            "https://inreadyhot.tail.ts.net, http://localhost",
            ["https://inreadyhot.tail.ts.net", "http://localhost"],
        ),
    ],
)
def test_cors_origins_parsing(monkeypatch, raw_value, expected):
    if raw_value is None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("CORS_ORIGINS", raw_value)

    settings = Settings(_env_file=None)
    assert settings.cors_origins == expected


def test_cors_origins_invalid_json_array_raises(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "[123]")
    with pytest.raises(ValueError, match="字符串数组"):
        Settings(_env_file=None)
