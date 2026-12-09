from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, TypeAdapter, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.engine import EngineConfig


class TeamUser(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1)
    display_name: str
    role: Literal["admin", "member"]


DEFAULT_USERS = [
    TeamUser(username="admin", password="admin123", display_name="管理员", role="admin"),
    TeamUser(username="ops1", password="ops123", display_name="选品运营A", role="member"),
    TeamUser(username="ops2", password="ops123", display_name="内容运营B", role="member"),
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite+aiosqlite:///./trend_radar.db"
    jwt_secret: SecretStr = SecretStr("development-only-replace-this-secret-before-deployment")
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_expire_hours: int = Field(default=72, gt=0)
    team_users_json: str | None = Field(default=None, repr=False)
    auto_seed_demo: bool = True
    scheduler_enabled: bool = False
    scheduler_timezone: str = "Asia/Shanghai"
    pipeline_mock_mode: bool = False
    media_storage_dir: str = "./media_storage"
    dashboard_public_url: str = "http://localhost:3000"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    tikhub_api_key: str = Field(default="", repr=False)
    tikhub_base_url: str = "https://api.tikhub.io"
    max_search_pages_per_keyword: int = Field(default=2, ge=0)
    daily_tikhub_call_cap: int = Field(default=500, ge=0)
    tiktok_provider: Literal["tikhub", "apify"] = "tikhub"
    apify_api_token: str = Field(default="", repr=False)
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = Field(default="", repr=False)
    ai_fast_model: str = ""
    ai_strong_model: str = ""
    max_ai_items_per_batch: int = Field(default=60, ge=0)
    asr_enabled: bool = False
    hermes_enabled: bool = False
    hermes_mode: Literal["cli", "webhook"] = "cli"
    hermes_target_channel: str = ""
    hermes_webhook_url: str = ""
    hermes_webhook_secret: str = Field(default="", repr=False)
    next_public_api_base_url: str = "/api/v1"

    def to_engine_config(self) -> EngineConfig:
        return EngineConfig(
            tikhub_api_key=self.tikhub_api_key,
            tikhub_base_url=self.tikhub_base_url,
            tiktok_provider=self.tiktok_provider,
            apify_token=self.apify_api_token,
            max_search_pages_per_keyword=self.max_search_pages_per_keyword,
            daily_tikhub_call_cap=self.daily_tikhub_call_cap,
            max_ai_items_per_batch=self.max_ai_items_per_batch,
            llm_api_base=self.openai_base_url,
            llm_api_key=self.openai_api_key,
            stage1_model=self.ai_fast_model or "gpt-4o-mini",
            stage2_model=self.ai_strong_model or "gpt-4o",
            asr_enabled=self.asr_enabled,
            media_storage_dir=Path(self.media_storage_dir),
            hermes_enabled=self.hermes_enabled,
            hermes_mode=self.hermes_mode,
            hermes_target_channel=self.hermes_target_channel,
            hermes_webhook_url=self.hermes_webhook_url,
            hermes_webhook_secret=self.hermes_webhook_secret,
            dashboard_base_url=self.dashboard_public_url,
        )

    @property
    def team_users(self) -> list[TeamUser]:
        if self.team_users_json:
            return TypeAdapter(list[TeamUser]).validate_json(self.team_users_json)
        return DEFAULT_USERS

    @model_validator(mode="after")
    def unique_usernames(self):
        names = [user.username for user in self.team_users]
        if len(set(names)) != len(names):
            raise ValueError("TEAM_USERS_JSON 包含重复的用户名")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
