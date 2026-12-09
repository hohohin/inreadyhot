from argparse import Namespace
from pathlib import Path

import httpx
import pytest
from alembic.config import Config

from alembic import command
from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'radar.sqlite').as_posix()}",
        media_storage_dir=str(tmp_path / "media"),
        auto_seed_demo=True,
        team_users_json="",
        dashboard_public_url="http://dashboard.test",
    )


@pytest.fixture
def migration_config(settings):
    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    return Config(str(ini), cmd_opts=Namespace(x=[f"database_url={settings.database_url}"]))


@pytest.fixture
def migrated(settings, migration_config):
    command.upgrade(migration_config, "head")
    return settings


@pytest.fixture
async def app(migrated):
    instance = create_app(migrated)
    async with instance.router.lifespan_context(instance):
        yield instance


@pytest.fixture
async def session(app):
    async with app.state.session_factory() as db:
        yield db


@pytest.fixture
async def async_client(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
def login(async_client):
    async def authenticate(username="ops1", password="ops123"):
        result = await async_client.post(
            "/api/v1/auth/login", json={"username": username, "password": password}
        )
        assert result.status_code == 200
        return {"Authorization": "Bearer " + result.json()["access_token"]}

    return authenticate
