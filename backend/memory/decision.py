"""
Program-side memory decisions:
- hard filters
- duplicate detection
- conflict detection
- threshold-based persistence decisions
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    CountryEpisodeMemory,
    CountryMemoryConflict,
    CountryPatternMemory,
)
from backend.memory.conflict_detection import detect_conflict
from backend.memory.scope_normalization import infer_canonical_family
from backend.schemas.memory import MemoryCandidate, MemoryDecision, MemoryDecisionTrace, MemoryScoreCard

logger = logging.getLogger(__name__)

HIGH_RISK_TYPES = {"risk_pattern", "claim_rule"}
PATTERN_TYPE_MAP = {
    "positioning_rule": "positioning",
    "audience_preference": "content",
    "content_preference": "content",
    "competition_pattern": "content",
    "asset_preference": "risk",
    "risk_pattern": "risk",
    "claim_rule": "risk",
    "procedural_hint": "procedural",
    "counterexample": "risk",
}


@dataclass
class DecisionArtifacts:
    decisions: list[MemoryDecision] = field(default_factory=list)
    traces: list[MemoryDecisionTrace] = field(default_factory=list)
    episodes_to_insert: list[dict] = field(default_factory=list)
    merges: list[tuple[int, str]] = field(default_factory=list)
    conflicts_to_insert: list[dict] = field(default_factory=list)
    pattern_candidate_ids: list[str] = field(default_factory=list)
    trace_only_candidate_ids: list[str] = field(default_factory=list)
    export_payload: dict = field(default_factory=dict)


async def decide_candidates(
    candidates: list[MemoryCandidate],
    scorecards: list[MemoryScoreCard],
    session: AsyncSession,
) -> DecisionArtifacts:
    artifacts = DecisionArtifacts()
    if not candidates:
        return artifacts

    score_map = {score.candidate_id: score for score in scorecards}
    for candidate in candidates:
        score = score_map.get(candidate.candidate_id)
        if score is None:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    hard_filter_result="not_checked",
                    duplicate_check_result="not_checked",
                    conflict_check_result="not_checked",
                    support_signal_count=0,
                    final_score=0.0,
                    final_decision="missing_scorecard",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="discard",
                    target_layer="none",
                    reason="missing_scorecard",
                )
            )
            continue

        hard_failure_reason = _hard_filter_failure(candidate)
        if hard_failure_reason is not None:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    hard_filter_result=hard_failure_reason,
                    duplicate_check_result="not_checked",
                    conflict_check_result="not_checked",
                    support_signal_count=0,
                    final_score=_compute_total_score(score),
                    final_decision="discard",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="discard",
                    target_layer="none",
                    reason=hard_failure_reason,
                )
            )
            continue

        exact_match = await _find_exact_duplicate(candidate, session)
        if exact_match is not None:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result=f"exact:{exact_match.id}",
                    conflict_check_result="not_checked",
                    support_signal_count=0,
                    final_score=_compute_total_score(score),
                    final_decision="merge_with_existing",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="merge_with_existing",
                    target_layer="episodic",
                    existing_memory_id=exact_match.id,
                    reason="exact_duplicate",
                )
            )
            artifacts.merges.append((exact_match.id, candidate.candidate_id))
            continue

        semantic_match = await _find_near_duplicate(candidate, session)
        if semantic_match is not None:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result=f"semantic:{semantic_match.id}",
                    conflict_check_result="not_checked",
                    support_signal_count=0,
                    final_score=_compute_total_score(score),
                    final_decision="merge_with_existing",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="merge_with_existing",
                    target_layer="episodic",
                    existing_memory_id=semantic_match.id,
                    reason="semantic_duplicate",
                )
            )
            artifacts.merges.append((semantic_match.id, candidate.candidate_id))
            continue

        conflict_pattern, conflict_reason = await _find_conflict_pattern(candidate, session)
        total_score = _compute_total_score(score)
        support_count = 0

        if conflict_pattern is not None:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result="pass",
                    conflict_check_result=f"pattern:{conflict_pattern.id}",
                    support_signal_count=0,
                    final_score=total_score,
                    final_decision="mark_conflict",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="mark_conflict",
                    target_layer="episodic",
                    conflict_with_pattern_id=conflict_pattern.id,
                    reason=conflict_reason,
                )
            )
            artifacts.episodes_to_insert.append(_candidate_to_episode_payload(candidate))
            artifacts.conflicts_to_insert.append(
                {
                    "_candidate_id": candidate.candidate_id,
                    "market": candidate.market,
                    "pattern_id": conflict_pattern.id,
                    "conflicting_episode_ids": "[]",
                    "conflict_reason": conflict_reason,
                    "status": "open",
                }
            )
            continue

        if total_score < 1.5:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result="pass",
                    conflict_check_result="pass",
                    support_signal_count=0,
                    final_score=total_score,
                    final_decision="discard",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="discard",
                    target_layer="none",
                    reason=f"low_total_score:{total_score:.2f}",
                )
            )
            continue

        quality_failure = _quality_gate_failure(candidate, total_score)
        if quality_failure is not None:
            downgraded_decision = "trace_only" if total_score >= 2.2 else "discard"
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result="pass",
                    conflict_check_result="pass",
                    support_signal_count=0,
                    final_score=total_score,
                    final_decision=downgraded_decision,
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision=downgraded_decision,
                    target_layer="none",
                    reason=quality_failure,
                )
            )
            if downgraded_decision == "trace_only":
                artifacts.trace_only_candidate_ids.append(candidate.candidate_id)
            continue

        if total_score < 2.2:
            artifacts.traces.append(
                MemoryDecisionTrace(
                    candidate_id=candidate.candidate_id,
                    duplicate_check_result="pass",
                    conflict_check_result="pass",
                    support_signal_count=0,
                    final_score=total_score,
                    final_decision="trace_only",
                )
            )
            artifacts.decisions.append(
                MemoryDecision(
                    candidate_id=candidate.candidate_id,
                    decision="trace_only",
                    target_layer="none",
                    reason=f"trace_only_score:{total_score:.2f}",
                )
            )
            artifacts.trace_only_candidate_ids.append(candidate.candidate_id)
            continue

        if total_score >= 2.8:
            support_count = await _estimate_support_count(candidate, session)
            if support_count >= 2:
                final_decision = "promote_to_pattern_candidate"
                artifacts.traces.append(
                    MemoryDecisionTrace(
                        candidate_id=candidate.candidate_id,
                        duplicate_check_result="pass",
                        conflict_check_result="pass",
                        support_signal_count=support_count,
                        final_score=total_score,
                        final_decision=final_decision,
                    )
                )
                artifacts.decisions.append(
                    MemoryDecision(
                        candidate_id=candidate.candidate_id,
                        decision=final_decision,
                        target_layer=_target_layer_for_candidate(candidate),
                        reason=f"high_score_and_support:{total_score:.2f}",
                    )
                )
                artifacts.pattern_candidate_ids.append(candidate.candidate_id)
                artifacts.episodes_to_insert.append(_candidate_to_episode_payload(candidate))
                continue

        artifacts.traces.append(
            MemoryDecisionTrace(
                candidate_id=candidate.candidate_id,
                duplicate_check_result="pass",
                conflict_check_result="pass",
                support_signal_count=support_count,
                final_score=total_score,
                final_decision="persist_as_episode",
            )
        )
        artifacts.decisions.append(
            MemoryDecision(
                candidate_id=candidate.candidate_id,
                decision="persist_as_episode",
                target_layer=_target_layer_for_candidate(candidate),
                reason=f"persist_score:{total_score:.2f}",
            )
        )
        artifacts.episodes_to_insert.append(_candidate_to_episode_payload(candidate))

    return artifacts


def _hard_filter_failure(candidate: MemoryCandidate) -> str | None:
    if not candidate.evidence_refs:
        return "missing_evidence_refs"
    if not candidate.source_blocks:
        return "missing_source_blocks"
    if not candidate.reusable:
        return "reusable_false"
    if not candidate.country_specific:
        return "country_specific_false"
    if not candidate.supported_by_evidence:
        return "supported_by_evidence_false"
    if len(candidate.statement.strip()) < 12:
        return "statement_too_short"
    if _is_low_information_statement(candidate.statement):
        return "low_information_statement"
    if candidate.candidate_type != "procedural_hint" and not candidate.scope:
        return "missing_scope"
    if candidate.candidate_type in HIGH_RISK_TYPES and candidate.confidence == "low":
        return "high_risk_low_confidence"
    return None


def _compute_total_score(score: MemoryScoreCard) -> float:
    return round(
        0.25 * score.transferability_score
        + 0.20 * score.country_specificity_score
        + 0.20 * score.evidence_strength_score
        + 0.15 * score.novelty_score
        + 0.10 * score.scope_clarity_score
        + 0.10 * score.stability_score,
        3,
    )


async def _find_exact_duplicate(
    candidate: MemoryCandidate,
    session: AsyncSession,
) -> CountryEpisodeMemory | None:
    normalized = _normalize_text(candidate.statement)
    rows = await session.execute(
        select(CountryEpisodeMemory).where(
            CountryEpisodeMemory.market == candidate.market,
            CountryEpisodeMemory.category == candidate.category,
            CountryEpisodeMemory.memory_type == candidate.candidate_type,
        ).limit(50)
    )
    for row in rows.scalars().all():
        if _normalize_text(row.statement) == normalized:
            return row
    return None


async def _find_near_duplicate(
    candidate: MemoryCandidate,
    session: AsyncSession,
    threshold: float = 0.92,
) -> CountryEpisodeMemory | None:
    scope_key = _build_scope_key(candidate)
    rows = await session.execute(
        select(CountryEpisodeMemory).where(
            CountryEpisodeMemory.market == candidate.market,
            CountryEpisodeMemory.category == candidate.category,
            CountryEpisodeMemory.memory_type == candidate.candidate_type,
        ).order_by(CountryEpisodeMemory.created_at.desc()).limit(25)
    )
    normalized = _normalize_text(candidate.statement)
    best_match: CountryEpisodeMemory | None = None
    best_score = 0.0
    for row in rows.scalars().all():
        if _build_scope_key_from_row(row) != scope_key:
            continue
        score = SequenceMatcher(None, normalized, _normalize_text(row.statement)).ratio()
        if score > best_score:
            best_score = score
            best_match = row
    if best_match is not None and best_score >= threshold:
        return best_match
    return None


async def _find_conflict_pattern(
    candidate: MemoryCandidate,
    session: AsyncSession,
) -> tuple[CountryPatternMemory | None, str]:
    pattern_type = PATTERN_TYPE_MAP.get(candidate.candidate_type)
    if pattern_type is None:
        return None, "pattern_type_not_supported"
    rows = await session.execute(
        select(CountryPatternMemory).where(
            CountryPatternMemory.market == candidate.market,
            CountryPatternMemory.category == candidate.category,
            CountryPatternMemory.pattern_type == pattern_type,
        ).order_by(
            CountryPatternMemory.freshness_score.desc(),
            CountryPatternMemory.support_count.desc(),
            CountryPatternMemory.last_consolidated_at.desc(),
        ).limit(20)
    )
    pattern_options = _filter_conflict_pattern_candidates(candidate, rows.scalars().all())
    if not pattern_options:
        return None, "no_pattern_candidates"

    try:
        verdict = await detect_conflict(
            candidate=candidate,
            pattern_options=pattern_options,
        )
        if verdict.final_is_conflict and verdict.best_conflict_pattern_id is not None:
            if _accept_conflict_verdict(verdict):
                for row in pattern_options:
                    if row.id == verdict.best_conflict_pattern_id:
                        matched_verdict = next(
                            (item for item in verdict.verdicts if item.pattern_id == row.id and item.is_conflict),
                            None,
                        )
                        reason = matched_verdict.reason_brief if matched_verdict is not None else "llm_conflict"
                        return row, reason
    except Exception as exc:
        logger.warning("[%s] conflict detection skill failed for %s: %s", candidate.market, candidate.candidate_id, exc)

    fallback = _find_conflict_pattern_fallback(candidate, pattern_options)
    if fallback is not None:
        return fallback, "fallback_rule_conflict"
    return None, "no_conflict"


def _filter_conflict_pattern_candidates(
    candidate: MemoryCandidate,
    pattern_options: list[CountryPatternMemory],
) -> list[CountryPatternMemory]:
    target_scope_key = _build_scope_key(candidate)
    filtered: list[tuple[float, CountryPatternMemory]] = []
    candidate_text = _normalize_text(candidate.statement)
    for row in pattern_options:
        sim = SequenceMatcher(None, candidate_text, _normalize_text(row.statement)).ratio()
        scope_bonus = 0.15 if row.scope_key == target_scope_key else 0.0
        claim_bonus = 0.10 if any(token and token in row.scope_key for token in candidate.claim_types[:2]) else 0.0
        asset_bonus = 0.08 if any(token and token in row.scope_key for token in candidate.asset_types[:2]) else 0.0
        total = sim + scope_bonus + claim_bonus + asset_bonus
        filtered.append((total, row))
    filtered.sort(key=lambda item: item[0], reverse=True)
    return [row for score, row in filtered[:5] if score >= 0.45]


def _accept_conflict_verdict(verdict) -> bool:
    best = next(
        (
            item
            for item in verdict.verdicts
            if item.pattern_id == verdict.best_conflict_pattern_id
        ),
        None,
    )
    if best is None:
        return False
    if not best.is_conflict:
        return False
    if best.confidence not in {"medium", "high"}:
        return False
    return True


def _find_conflict_pattern_fallback(
    candidate: MemoryCandidate,
    pattern_options: list[CountryPatternMemory],
) -> CountryPatternMemory | None:
    statement = _normalize_text(candidate.statement)
    negative_markers = {"避免", "不要", "禁止", "不能", "优先检查", "高风险"}
    statement_has_negative = any(marker in candidate.statement for marker in negative_markers)
    for row in pattern_options:
        pattern_has_negative = any(marker in row.statement for marker in negative_markers)
        sim = SequenceMatcher(None, statement, _normalize_text(row.statement)).ratio()
        if sim >= 0.55 and statement_has_negative != pattern_has_negative:
            return row
    return None


async def _estimate_support_count(
    candidate: MemoryCandidate,
    session: AsyncSession,
) -> int:
    target_scope_key = _build_scope_key(candidate)
    rows = await session.execute(
        select(CountryEpisodeMemory).where(
            CountryEpisodeMemory.market == candidate.market,
            CountryEpisodeMemory.category == candidate.category,
            CountryEpisodeMemory.memory_type == candidate.candidate_type,
        ).limit(50)
    )
    normalized = _normalize_text(candidate.statement)
    exact_support = 0
    scope_support = 0
    type_support = 0
    for row in rows.scalars().all():
        type_support += 1
        if _build_scope_key_from_row(row) == target_scope_key:
            scope_support += 1
        sim = SequenceMatcher(None, normalized, _normalize_text(row.statement)).ratio()
        if sim >= 0.75:
            exact_support += 1
    return max(exact_support, scope_support, min(type_support, 1))


def _candidate_to_episode_payload(candidate: MemoryCandidate) -> dict:
    return {
        "market": candidate.market,
        "product_id": None,
        "platform": candidate.platform,
        "category": candidate.category,
        "subcategory": candidate.subcategory,
        "claim_types": json.dumps(candidate.claim_types, ensure_ascii=False),
        "asset_types": json.dumps(candidate.asset_types, ensure_ascii=False),
        "memory_type": candidate.candidate_type,
        "statement": candidate.statement,
        "rationale": "",
        "applicability_scope": json.dumps(candidate.scope, ensure_ascii=False),
        "confidence": candidate.confidence,
        "novelty_score": 0.0,
        "reusable": 1 if candidate.reusable else 0,
        "country_specific": 1 if candidate.country_specific else 0,
        "evidence_refs": json.dumps(candidate.evidence_refs, ensure_ascii=False),
        "source_run_id": candidate.candidate_id,
        "expires_at": None,
    }


def _target_layer_for_candidate(candidate: MemoryCandidate) -> str:
    if candidate.candidate_type == "procedural_hint":
        return "procedural"
    return "episodic"


def _quality_gate_failure(candidate: MemoryCandidate, total_score: float) -> str | None:
    if (candidate.scope or {}).get("conditional_only"):
        return "conditional_scope_only"
    if not candidate.persist_recommendation and total_score < 2.8:
        return "persist_recommendation_false"
    if candidate.candidate_type == "content_preference" and total_score < 2.8:
        return "content_preference_below_quality_bar"
    if candidate.candidate_type == "procedural_hint" and len(candidate.source_blocks) < 2:
        return "procedural_hint_needs_multi_source_support"
    if candidate.candidate_type in {"positioning_rule", "audience_preference"} and len(candidate.evidence_refs) < 2:
        return "insufficient_evidence_density"
    return None


def _is_low_information_statement(statement: str) -> bool:
    normalized = _normalize_text(statement)
    if not normalized:
        return True
    generic_markers = {
        "需要本地化",
        "需要调整",
        "建议优化",
        "注意文化差异",
        "注意用户偏好",
        "适合当地市场",
    }
    if normalized in generic_markers:
        return True
    if len(set(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", normalized))) < 8:
        return True
    return False


def _build_scope_key(candidate: MemoryCandidate) -> str:
    scope = candidate.scope or {}
    claim_key = ",".join(candidate.claim_types[:2]) if candidate.claim_types else "none"
    asset_key = ",".join(candidate.asset_types[:2]) if candidate.asset_types else "none"
    platform_key = candidate.platform or "none"
    family_key = str(
        infer_canonical_family(
            explicit_family=scope.get("product_family"),
            subcategory=candidate.subcategory,
            statement=candidate.statement,
            scope=scope,
        ) or "none"
    )
    function_tags = scope.get("function_tags") or []
    if not isinstance(function_tags, list):
        function_tags = []
    use_case_tags = scope.get("use_case_tags") or []
    if not isinstance(use_case_tags, list):
        use_case_tags = []
    function_key = ",".join(str(item) for item in function_tags[:2]) if function_tags else "none"
    use_case_key = ",".join(str(item) for item in use_case_tags[:2]) if use_case_tags else "none"
    return f"{candidate.market}|{platform_key}|{candidate.category}|{family_key}|{claim_key}|{asset_key}|{function_key}|{use_case_key}"


def _build_scope_key_from_row(row: CountryEpisodeMemory) -> str:
    claim_types = json.loads(row.claim_types or "[]")
    asset_types = json.loads(row.asset_types or "[]")
    scope = json.loads(row.applicability_scope or "{}") if row.applicability_scope else {}
    claim_key = ",".join(claim_types[:2]) if claim_types else "none"
    asset_key = ",".join(asset_types[:2]) if asset_types else "none"
    platform_key = row.platform or "none"
    family_key = str(
        infer_canonical_family(
            explicit_family=scope.get("product_family"),
            subcategory=row.subcategory,
            statement=row.statement,
            scope=scope,
        ) or "none"
    )
    function_tags = scope.get("function_tags") or []
    if not isinstance(function_tags, list):
        function_tags = []
    use_case_tags = scope.get("use_case_tags") or []
    if not isinstance(use_case_tags, list):
        use_case_tags = []
    function_key = ",".join(str(item) for item in function_tags[:2]) if function_tags else "none"
    use_case_key = ",".join(str(item) for item in use_case_tags[:2]) if use_case_tags else "none"
    return f"{row.market}|{platform_key}|{row.category}|{family_key}|{claim_key}|{asset_key}|{function_key}|{use_case_key}"


def _normalize_text(text: str) -> str:
    lowered = text.strip().lower()
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = re.sub(r"[^\w\u4e00-\u9fff ]+", "", lowered)
    return lowered


def make_statement_hash(statement: str) -> str:
    normalized = _normalize_text(statement)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
