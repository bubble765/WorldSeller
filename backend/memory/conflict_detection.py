"""
Compatibility wrapper for the memory conflict review skill.
"""
from __future__ import annotations

from backend.db.models import CountryPatternMemory
from backend.schemas.memory import ConflictVerdictList, MemoryCandidate
from backend.skills.memory_conflict_review import run as run_memory_conflict_review


async def detect_conflict(
    *,
    candidate: MemoryCandidate,
    pattern_options: list[CountryPatternMemory],
) -> ConflictVerdictList:
    return await run_memory_conflict_review(candidate=candidate, pattern_options=pattern_options)
