"""
MemoryScoringSkill: score memory candidates on six fixed dimensions.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from backend.schemas.memory import (
    EpisodeMemoryLite,
    MemoryCandidate,
    MemoryScoreCard,
    MemoryScoreCardList,
    PatternMemoryLite,
)
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class MemoryScoreDraft(BaseModel):
    candidate_id: str
    transferability_score: int = Field(ge=0, le=3)
    country_specificity_score: int = Field(ge=0, le=3)
    evidence_strength_score: int = Field(ge=0, le=3)
    novelty_score: int = Field(ge=0, le=3)
    scope_clarity_score: int = Field(ge=0, le=3)
    stability_score: int = Field(ge=0, le=3)
    score_reason_brief: str = ""


class MemoryScoreDraftList(BaseModel):
    memory_scorecards: list[MemoryScoreDraft] = Field(default_factory=list)


async def run(
    *,
    market: str,
    category: str,
    candidates: list[MemoryCandidate],
    related_episodes: list[EpisodeMemoryLite],
    related_patterns: list[PatternMemoryLite],
) -> MemoryScoreCardList:
    client, cfg = get_instructor_client("reflection")
    prompt = _build_prompt(
        market=market,
        category=category,
        candidates=candidates,
        related_episodes=related_episodes,
        related_patterns=related_patterns,
    )
    output = await call_with_retry(
        client,
        MemoryScoreDraftList,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] memory scoring skill returned %d scorecards", market, len(output.memory_scorecards))
    return MemoryScoreCardList(
        memory_scorecards=[MemoryScoreCard(**item.model_dump()) for item in output.memory_scorecards]
    )


def _build_prompt(
    *,
    market: str,
    category: str,
    candidates: list[MemoryCandidate],
    related_episodes: list[EpisodeMemoryLite],
    related_patterns: list[PatternMemoryLite],
) -> str:
    candidate_text = "\n".join(
        [
            f"- candidate_id={c.candidate_id}; type={c.candidate_type}; statement={c.statement}; "
            f"claim_types={c.claim_types}; asset_types={c.asset_types}; source_blocks={c.source_blocks}; "
            f"evidence_refs={c.evidence_refs}; reusable={c.reusable}; country_specific={c.country_specific}; "
            f"supported_by_evidence={c.supported_by_evidence}; time_sensitivity={c.time_sensitivity}; scope={c.scope}"
            for c in candidates
        ]
    )
    episode_text = "\n".join(
        f"- id={m.id}; type={m.memory_type}; statement={m.statement}; confidence={m.confidence}"
        for m in related_episodes[:8]
    ) or "- none"
    pattern_text = "\n".join(
        f"- id={m.id}; type={m.pattern_type}; scope_key={m.scope_key}; statement={m.statement}; support_count={m.support_count}"
        for m in related_patterns[:8]
    ) or "- none"

    return f"""你是国家专家记忆评分器。请仅输出结构化 JSON。

任务：对每条 MemoryCandidate 输出 6 个维度的 0~3 分数。

评分维度：
- transferability_score：换一个同类商品后是否仍可复用
- country_specificity_score：是否明显体现 {market} 市场特征
- evidence_strength_score：证据引用是否足够支持该 candidate
- novelty_score：相对已有 episodic/pattern 是否有新增量
- scope_clarity_score：适用范围是否清晰
- stability_score：是否属于相对稳定经验，而不是短时热点

打分约束：
- 每个 candidate 必须返回 1 条 score
- candidate_id 必须与输入一致
- score_reason_brief 使用中文，15 个字以内
- 若 reusable/country_specific/supported_by_evidence 为 false，对应相关分数应为 0 或 1

上下文：
market={market}
category={category}

Candidates:
{candidate_text}

Related episodic memories:
{episode_text}

Related pattern memories:
{pattern_text}
"""
