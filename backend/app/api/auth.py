import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import Config
from app.schemas import Login, LoginOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


def unauthorized():
    return HTTPException(401, "凭据无效", headers={"WWW-Authenticate": "Bearer"})


@router.post("/login")
async def login(payload: Login, settings: Config) -> LoginOut:
    user = next((u for u in settings.team_users if u.username == payload.username), None)
    if user is None or not secrets.compare_digest(
        user.password.get_secret_value().encode(), payload.password.encode()
    ):
        raise unauthorized()
    token = jwt.encode(
        {
            "sub": user.username,
            "exp": datetime.now(UTC) + timedelta(hours=settings.jwt_expire_hours),
        },
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return LoginOut(access_token=token, user=UserOut.model_validate(user))


def current_user(
    settings: Config, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> UserOut:
    if credentials is None:
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise unauthorized() from None
    for user in settings.team_users:
        if user.username == claims["sub"]:
            return UserOut.model_validate(user)
    raise unauthorized()


User = Annotated[UserOut, Depends(current_user)]


@router.get("/me")
async def me(user: User) -> UserOut:
    return user
