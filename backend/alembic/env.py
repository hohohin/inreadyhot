import asyncio
import os

from alembic import context
from sqlalchemy import make_url

from app.config import get_settings
from app.db.models import Base
from app.db.session import make_engine

url = (
    context.get_x_argument(as_dictionary=True).get("database_url")
    or os.getenv("DATABASE_URL")
    or get_settings().database_url
)


def configure(connection=None):
    context.configure(
        connection=connection,
        url=url,
        target_metadata=Base.metadata,
        literal_binds=context.is_offline_mode(),
        transactional_ddl=True,
        render_as_batch=make_url(url).get_backend_name() == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online():
    engine = make_engine(url)
    try:
        async with engine.begin() as connection:
            if engine.dialect.name == "sqlite":
                # sqlite3 legacy transaction mode otherwise commits DDL before the version stamp.
                await connection.exec_driver_sql("BEGIN")
            await connection.run_sync(configure)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    configure()
else:
    asyncio.run(run_online())
