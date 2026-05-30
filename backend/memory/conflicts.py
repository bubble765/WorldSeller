"""
Conflict-memory lifecycle helpers.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import CountryMemoryConflict, CountryPatternMemory
from backend.db.session import commit_with_retry
from backend.memory.patterns import compute_pattern_decayed_freshness


async def recompute_pattern_conflict_stats(
    session: AsyncSession,
    *,
    pattern_ids: list[int],
) -> None:
    if not pattern_ids:
        return

    unique_ids = sorted(set(pattern_ids))
    now = datetime.utcnow()
    for pattern_id in unique_ids:
        pattern_result = await session.execute(
            select(CountryPatternMemory).where(CountryPatternMemory.id == pattern_id).limit(1)
        )
        row = pattern_result.scalar_one_or_none()
        if row is None:
            continue

        conflict_count_result = await session.execute(
            select(func.count(CountryMemoryConflict.id)).where(
                CountryMemoryConflict.pattern_id == pattern_id,
                CountryMemoryConflict.status == "open",
            )
        )
        open_conflict_count = conflict_count_result.scalar_one()
        row.contradiction_count = open_conflict_count
        row.freshness_score = compute_pattern_decayed_freshness(
            support_count=row.support_count or 0,
            contradiction_count=row.contradiction_count or 0,
            last_validated_at=row.last_validated_at,
            now=now,
        )

    await commit_with_retry(session)


async def update_memory_conflict_status(
    session: AsyncSession,
    *,
    conflict_id: int,
    new_status: str,
) -> CountryMemoryConflict | None:
    result = await session.execute(
        select(CountryMemoryConflict).where(CountryMemoryConflict.id == conflict_id).limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None

    row.status = new_status
    await commit_with_retry(session)

    if row.pattern_id is not None:
        await recompute_pattern_conflict_stats(session, pattern_ids=[row.pattern_id])
    return row


async def list_memory_conflicts(
    session: AsyncSession,
    *,
    market: str | None = None,
    status: str | None = None,
) -> list[CountryMemoryConflict]:
    stmt = select(CountryMemoryConflict).order_by(
        CountryMemoryConflict.created_at.desc(),
        CountryMemoryConflict.id.desc(),
    )
    if market:
        stmt = stmt.where(CountryMemoryConflict.market == market)
    if status:
        stmt = stmt.where(CountryMemoryConflict.status == status)
    result = await session.execute(stmt)
    return list(result.scalars().all())
