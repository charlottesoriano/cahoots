from uuid import uuid4
from sqlmodel import SQLModel, create_engine, Session
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession
from core.config import settings

# Supabase gives you a postgresql:// URL — SQLAlchemy's async driver needs
# postgresql+asyncpg:// instead, so swap the prefix
ASYNC_DATABASE_URL = settings.DATABASE_URL.replace(
    "postgresql://", "postgresql+asyncpg://"
)

# queries contain emails, push tokens and invite links, so they only go to the log while
# debugging (DEBUG=true in .env)
engine = create_async_engine(ASYNC_DATABASE_URL, echo=settings.DEBUG, hide_parameters=not settings.DEBUG)

# the notification worker asks for work every 2 seconds. it has its own engine so that
# doesn't fill the logs (no echo) or use up the API's connections.
# connect_args: Supabase's transaction pooler (port 6543) can switch connections between
# queries, which breaks reused prepared statements. this turns the reuse off
worker_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    pool_size=1,
    max_overflow=1,
    hide_parameters=not settings.DEBUG,
    pool_pre_ping=True,
    connect_args={
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
    },
)

async def get_session():
    async with AsyncSession(engine) as session:
        yield session