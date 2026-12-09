from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import auth, batches, catalog, contents, digest
from app.config import Settings, get_settings
from app.db.seed import seed_default_niches, seed_demo_data
from app.db.session import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    root = Path(settings.media_storage_dir).resolve()
    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app):
        root.mkdir(parents=True, exist_ok=True)
        try:
            async with sessions.begin() as session:
                if settings.auto_seed_demo:
                    await seed_demo_data(session, root)
                else:
                    await seed_default_niches(session)
            yield
        finally:
            await engine.dispose()

    api = FastAPI(title="半日热点雷达", version="1.0", lifespan=lifespan)
    api.state.settings = settings
    api.state.session_factory = sessions
    api.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    for router in (auth.router, batches.router, contents.router, catalog.router, digest.router):
        api.include_router(router, prefix="/api/v1")
    api.mount("/media", StaticFiles(directory=root, check_dir=False), name="media")
    return api


app = create_app()
