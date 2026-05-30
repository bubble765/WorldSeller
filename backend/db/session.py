import asyncio

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool
from .models import Base
from backend.config import settings


IS_SQLITE = settings.DATABASE_URL.startswith("sqlite")

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
    poolclass=NullPool if IS_SQLITE else None,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Create all tables. Safe to call multiple times — skips existing tables."""
    attempts = 3
    last_exc: Exception | None = None
    for _ in range(attempts):
        try:
            async with engine.begin() as conn:
                if IS_SQLITE:
                    try:
                        await conn.exec_driver_sql("PRAGMA journal_mode=WAL;")
                    except OperationalError:
                        pass
                    await conn.exec_driver_sql("PRAGMA synchronous=NORMAL;")
                    await conn.exec_driver_sql("PRAGMA busy_timeout=30000;")
                    await conn.exec_driver_sql("PRAGMA foreign_keys=ON;")
                await conn.run_sync(Base.metadata.create_all)
                if IS_SQLITE:
                    await _apply_sqlite_schema_patches(conn)
            return
        except OperationalError as exc:
            last_exc = exc
            import asyncio
            await asyncio.sleep(1)
    if last_exc is not None:
        raise last_exc


async def get_db() -> AsyncSession:
    """FastAPI dependency: yields an async DB session."""
    async with AsyncSessionLocal() as session:
        yield session


async def commit_with_retry(session: AsyncSession, attempts: int = 5, delay_seconds: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            await session.commit()
            return
        except OperationalError as exc:
            last_exc = exc
            if "locked" not in str(exc).lower() or attempt == attempts:
                raise
            await session.rollback()
            await asyncio.sleep(delay_seconds * attempt)
    if last_exc is not None:
        raise last_exc


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


async def _apply_sqlite_schema_patches(conn) -> None:
    await _ensure_sqlite_column(
        conn,
        table_name="country_procedural_memory",
        column_name="subcategory",
        column_sql="TEXT",
    )
    await _ensure_sqlite_column(
        conn,
        table_name="country_expert_summary",
        column_name="top_patterns",
        column_sql="TEXT DEFAULT '[]'",
    )
    await _ensure_sqlite_column(
        conn,
        table_name="country_expert_summary",
        column_name="risk_summary",
        column_sql="TEXT DEFAULT ''",
    )
    await _ensure_sqlite_column(
        conn,
        table_name="country_expert_summary",
        column_name="procedural_hint_text",
        column_sql="TEXT DEFAULT ''",
    )
    await _ensure_sqlite_column(
        conn,
        table_name="country_expert_summary",
        column_name="scoped_summaries",
        column_sql="TEXT DEFAULT '{}'",
    )
    await _ensure_sqlite_column(
        conn,
        table_name="workflow_runs",
        column_name="output_summary_json",
        column_sql="TEXT DEFAULT '{}'",
    )


async def _ensure_sqlite_column(conn, *, table_name: str, column_name: str, column_sql: str) -> None:
    pragma_result = await conn.exec_driver_sql(f"PRAGMA table_info({table_name});")
    existing_columns = {row[1] for row in pragma_result.fetchall()}
    if column_name in existing_columns:
        return
    await conn.exec_driver_sql(
        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql};"
    )
