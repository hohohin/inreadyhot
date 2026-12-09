from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.session import get_db


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


Db = Annotated[AsyncSession, Depends(get_db)]
Config = Annotated[Settings, Depends(app_settings)]
