"""
Memory scoring pipeline:
- takes bounded candidates
- asks the LLM to score reusability on 6 fixed dimensions
"""
from __future__ import annotations

import logging

from backend.schemas.memory import (
    EpisodeMemoryLite,
    MemoryCandidate,
    MemoryScoreCard,
    MemoryScoreCardList,
    PatternMemoryLite,
)
from backend.skills.memory_scoring import run as run_memory_scoring_skill

logger = logging.getLogger(__name__)


async def score_candidates(
    market: str,
    category: str,
    candidates: list[MemoryCandidate],
    related_episodes: list[EpisodeMemoryLite] | None = None,
    related_patterns: list[PatternMemoryLite] | None = None,
) -> list[MemoryScoreCard]:
    if not candidates:
        return []

    output = await run_memory_scoring_skill(
        market=market,
        category=category,
        candidates=candidates,
        related_episodes=related_episodes or [],
        related_patterns=related_patterns or [],
    )

    score_by_id = {item.candidate_id: item for item in output.memory_scorecards}
    ordered_scores: list[MemoryScoreCard] = []
    for candidate in candidates:
        score = score_by_id.get(candidate.candidate_id)
        if score is None:
            logger.warning("[%s] missing score for candidate_id=%s; defaulting to zeros", market, candidate.candidate_id)
            ordered_scores.append(
                MemoryScoreCard(
                    candidate_id=candidate.candidate_id,
                    transferability_score=0,
                    country_specificity_score=0,
                    evidence_strength_score=0,
                    novelty_score=0,
                    scope_clarity_score=0,
                    stability_score=0,
                    score_reason_brief="missing_score",
                )
            )
            continue
        ordered_scores.append(MemoryScoreCard(**score.model_dump()))

    logger.info("[%s] scored %d memory candidates", market, len(ordered_scores))
    return ordered_scores
