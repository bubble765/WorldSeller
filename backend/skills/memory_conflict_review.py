"""
MemoryConflictReviewSkill: judge whether a new candidate truly conflicts with existing patterns.
"""
from __future__ import annotations

import logging

from backend.db.models import CountryPatternMemory
from backend.schemas.memory import (
    ConflictDetectionInput,
    ConflictPatternOption,
    ConflictVerdictList,
    MemoryCandidate,
)
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)

MAX_PATTERN_OPTIONS = 5


async def run(
    *,
    candidate: MemoryCandidate,
    pattern_options: list[CountryPatternMemory],
) -> ConflictVerdictList:
    if not pattern_options:
        return ConflictVerdictList()

    client, cfg = get_instructor_client("reflection")
    bounded_options = pattern_options[:MAX_PATTERN_OPTIONS]
    conflict_input = ConflictDetectionInput(
        candidate_id=candidate.candidate_id,
        market=candidate.market,
        category=candidate.category,
        subcategory=candidate.subcategory,
        candidate_type=candidate.candidate_type,
        candidate_statement=candidate.statement,
        candidate_scope=candidate.scope,
        candidate_claim_types=candidate.claim_types,
        candidate_asset_types=candidate.asset_types,
        candidate_evidence_refs=candidate.evidence_refs,
        pattern_options=[
            ConflictPatternOption(
                pattern_id=row.id,
                pattern_type=row.pattern_type,
                scope_key=row.scope_key,
                statement=row.statement,
                support_count=row.support_count or 0,
                contradiction_count=row.contradiction_count or 0,
                confidence=row.confidence,
                freshness_score=row.freshness_score or 0.0,
            )
            for row in bounded_options
        ],
    )
    prompt = _build_prompt(conflict_input)
    output = await call_with_retry(
        client,
        ConflictVerdictList,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] memory conflict review skill completed for candidate=%s", candidate.market, candidate.candidate_id)
    return output


def _build_prompt(conflict_input: ConflictDetectionInput) -> str:
    pattern_text = "\n".join(
        [
            f"- pattern_id={item.pattern_id}; pattern_type={item.pattern_type}; scope_key={item.scope_key}; "
            f"statement={item.statement}; support_count={item.support_count}; contradiction_count={item.contradiction_count}; "
            f"confidence={item.confidence}; freshness_score={item.freshness_score}"
            for item in conflict_input.pattern_options
        ]
    ) or "- none"

    return f"""你是国家专家记忆冲突裁决器。请仅输出结构化 JSON。

任务：判断 1 条新 candidate 与候选 pattern 列表之间，是否存在真正需要写入 conflict 队列的冲突。

candidate:
- candidate_id={conflict_input.candidate_id}
- market={conflict_input.market}
- category={conflict_input.category}
- subcategory={conflict_input.subcategory}
- candidate_type={conflict_input.candidate_type}
- statement={conflict_input.candidate_statement}
- scope={conflict_input.candidate_scope}
- claim_types={conflict_input.candidate_claim_types}
- asset_types={conflict_input.candidate_asset_types}
- evidence_refs={conflict_input.candidate_evidence_refs}

pattern_options:
{pattern_text}

输出规则：
1. 只有在“同一主题、同一适用范围附近、结论方向明显相反”时才标记 is_conflict=true
2. 如果只是 scope 不同、时间窗口不同、证据强弱不同，要在 conflict_type 中体现
3. 若没有真正冲突，best_conflict_pattern_id 必须为 null，final_is_conflict 必须为 false
4. confidence 只能填写 low / medium / high
5. reason_brief 使用中文，20 字以内
6. 优先选择 1 条最相关冲突 pattern 作为 best_conflict_pattern_id
"""
