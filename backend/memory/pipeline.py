"""
End-to-end memory pipeline orchestration.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

import chromadb

from backend.db.models import (
    CountryEpisodeMemory,
    CountryMemoryConflict,
    CountryPatternMemory,
    CountryProceduralMemory,
)
from backend.db.session import commit_with_retry
from backend.memory.conflicts import recompute_pattern_conflict_stats
from backend.memory.decision import DecisionArtifacts, decide_candidates
from backend.memory.extraction import (
    ExtractionDiagnostics,
    build_memory_extraction_input,
    extract_candidates,
)
from backend.memory.patterns import compute_pattern_base_freshness
from backend.memory.scope_normalization import (
    apply_uv_bias_guard,
    infer_canonical_family,
    normalize_scope_dict,
)
from backend.memory.scoring import score_candidates
from backend.memory.summary_updater import update_summary
from backend.skills.memory_reusability_judge import run as run_memory_reusability_judge
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.memory import EpisodeMemoryLite, MemoryCandidate, PatternMemoryLite
from backend.schemas.product import ProductProfile

logger = logging.getLogger(__name__)


@dataclass
class PersistResult:
    candidate_episode_map: dict[str, int]
    conflict_episode_map: dict[str, list[int]]
    conflict_pattern_ids: dict[str, int]


def _canonicalize_candidates(
    candidates: list[MemoryCandidate],
    *,
    market: str,
    category: str,
    subcategory: str | None,
    platform: str | None,
    product_family: str | None,
    product_family_secondary: list[str] | None,
    function_tags: list[str] | None,
    use_case_tags: list[str] | None,
) -> None:
    normalized_family = infer_canonical_family(
        explicit_family=product_family,
        subcategory=subcategory,
    ) or product_family or subcategory
    for candidate in candidates:
        candidate.market = market
        candidate.category = category
        candidate.subcategory = normalized_family
        candidate.platform = platform
        candidate.claim_types = _unique_compact_texts(candidate.claim_types, limit=3)
        candidate.asset_types = _unique_compact_texts(candidate.asset_types, limit=3)
        candidate.source_blocks = _unique_compact_texts(candidate.source_blocks, limit=4)
        candidate.evidence_refs = _unique_compact_texts(candidate.evidence_refs, limit=5)
        candidate.statement = _canonicalize_statement(candidate.statement, candidate.candidate_type)
        candidate.scope = _canonicalize_scope(
            candidate.scope,
            category=category,
            subcategory=normalized_family,
            platform=platform,
            claim_types=candidate.claim_types,
            asset_types=candidate.asset_types,
            product_family=normalized_family,
            product_family_secondary=product_family_secondary or [],
            function_tags=function_tags or [],
            use_case_tags=use_case_tags or [],
        )
        candidate.scope = normalize_scope_dict(
            category=category,
            subcategory=candidate.subcategory,
            product_family=normalized_family,
            scope=candidate.scope,
        )
        candidate.subcategory = str(candidate.scope.get("subcategory") or candidate.subcategory or "")
        rewritten_statement, bias_flags, conditional_only = apply_uv_bias_guard(
            statement=candidate.statement,
            candidate_type=candidate.candidate_type,
            function_tags=list(candidate.scope.get("function_tags") or []),
        )
        candidate.statement = _canonicalize_statement(rewritten_statement, candidate.candidate_type)
        if bias_flags:
            existing_flags = candidate.scope.get("bias_flags") or []
            if not isinstance(existing_flags, list):
                existing_flags = []
            candidate.scope["bias_flags"] = _unique_compact_texts(
                [*existing_flags, *bias_flags],
                limit=6,
            )
        if conditional_only:
            candidate.scope["conditional_only"] = True
            candidate.persist_recommendation = False
            if candidate.confidence == "high":
                candidate.confidence = "medium"


def _canonicalize_statement(statement: str, candidate_type: str) -> str:
    text = _compact_text(statement)
    if not text:
        return ""
    text = re.sub(r"^(在|针对|对于)?[^，。；]{0,12}(市场|用户|消费者)[:,：， ]*", "", text)
    text = re.sub(r"^(建议|需要|应当|应该|可以)[:：， ]*", "", text)
    text = re.sub(r"[。；]{2,}", "。", text)
    first_sentence = re.split(r"[。！？]", text)[0].strip()
    text = first_sentence or text

    if candidate_type == "procedural_hint":
        text = re.sub(r"^(先|优先|首先)[:：， ]*", "", text)
        text = f"优先检查{text}"
    elif candidate_type in {"risk_pattern", "claim_rule", "counterexample"}:
        if not any(marker in text for marker in ("避免", "不要", "警惕", "高风险", "不能")):
            text = f"高风险：{text}"
    elif candidate_type in {"positioning_rule", "audience_preference", "content_preference", "competition_pattern"}:
        text = re.sub(r"^(用户|消费者|市场)偏好[:：， ]*", "", text)

    text = _compact_text(text).rstrip("，、；:：")
    if len(text) > 72:
        text = text[:71] + "…"
    return text


def _canonicalize_scope(
    scope: dict,
    *,
    category: str,
    subcategory: str | None,
    platform: str | None,
    claim_types: list[str],
    asset_types: list[str],
    product_family: str | None,
    product_family_secondary: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
) -> dict:
    normalized: dict[str, object] = {}
    if category:
        normalized["category"] = category
    if subcategory:
        normalized["subcategory"] = subcategory
    if platform:
        normalized["platform"] = platform
    if product_family:
        normalized["product_family"] = product_family
    if product_family_secondary:
        normalized["product_family_secondary"] = product_family_secondary[:2]
    if claim_types:
        normalized["claim_types"] = claim_types[:2]
    if asset_types:
        normalized["asset_types"] = asset_types[:2]
    if function_tags:
        normalized["function_tags"] = function_tags[:4]
    if use_case_tags:
        normalized["use_case_tags"] = use_case_tags[:4]

    for key in sorted((scope or {}).keys()):
        value = scope[key]
        key_text = _compact_text(str(key))
        if not key_text or key_text in normalized:
            continue
        if isinstance(value, str):
            value_text = _compact_text(value)
            if value_text:
                normalized[key_text] = value_text
            continue
        if isinstance(value, list):
            list_value = _unique_compact_texts([str(item) for item in value], limit=4)
            if list_value:
                normalized[key_text] = list_value
            continue
        if value is not None:
            normalized[key_text] = value
    return normalized


def _unique_compact_texts(values: list[str], *, limit: int) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _compact_text(value)
        if not text or text in seen:
            continue
        seen.add(text)
        items.append(text)
        if len(items) >= limit:
            break
    return items


def _compact_text(value: str) -> str:
    return " ".join((value or "").split())


async def _apply_reusability_skill(
    *,
    market: str,
    category: str,
    product_family: str | None,
    function_tags: list[str],
    candidates: list[MemoryCandidate],
) -> None:
    if not candidates:
        return
    output = await run_memory_reusability_judge(
        market=market,
        category=category,
        product_family=product_family,
        function_tags=function_tags,
        candidates=candidates,
    )
    verdict_map = {item.candidate_id: item for item in output.verdicts}
    for candidate in candidates:
        verdict = verdict_map.get(candidate.candidate_id)
        if verdict is None:
            continue
        candidate.reusable = bool(candidate.reusable and verdict.reusable)
        candidate.persist_recommendation = bool(candidate.persist_recommendation and verdict.persist_recommendation)
        if verdict.conditional_only:
            candidate.scope["conditional_only"] = True
            candidate.reusable = False
            candidate.persist_recommendation = False
        if verdict.reason_brief:
            candidate.scope["reusability_reason"] = _compact_text(verdict.reason_brief)


async def run_memory_pipeline(
    *,
    product_profile: ProductProfile,
    country_plan: CountryLaunchPlan,
    session: AsyncSession,
    platform: str | None = None,
    chroma_client: chromadb.PersistentClient | None = None,
) -> DecisionArtifacts:
    canonical_subcategory = infer_canonical_family(
        explicit_family=getattr(product_profile, "product_family", None),
        subcategory=product_profile.subcategory or None,
        statement=product_profile.title,
    ) or product_profile.subcategory or getattr(product_profile, "product_family", None)

    memory_input = build_memory_extraction_input(
        product_profile=product_profile,
        country_plan=country_plan,
        platform=platform,
        subcategory=canonical_subcategory or None,
    )

    candidates, extraction_diagnostics = await extract_candidates(memory_input)
    _canonicalize_candidates(
        candidates,
        market=country_plan.market,
        category=product_profile.category,
        subcategory=canonical_subcategory or None,
        platform=platform,
        product_family=getattr(product_profile, "product_family", None),
        product_family_secondary=list(getattr(product_profile, "product_family_secondary", []) or []),
        function_tags=list(getattr(product_profile, "function_tags", []) or []),
        use_case_tags=list(getattr(product_profile, "use_case_tags", []) or []),
    )
    await _apply_reusability_skill(
        market=country_plan.market,
        category=product_profile.category,
        product_family=canonical_subcategory or getattr(product_profile, "product_family", None),
        function_tags=list(getattr(product_profile, "function_tags", []) or []),
        candidates=candidates,
    )
    related_episodes = await _load_related_episodes(country_plan.market, product_profile.category, session)
    related_patterns = await _load_related_patterns(country_plan.market, product_profile.category, session)
    scorecards = await score_candidates(
        market=country_plan.market,
        category=product_profile.category,
        candidates=candidates,
        related_episodes=related_episodes,
        related_patterns=related_patterns,
    )
    artifacts = await decide_candidates(candidates, scorecards, session)

    persist_result = await _persist_decision_artifacts(
        artifacts=artifacts,
        product_id=product_profile.product_id,
        platform=platform,
        session=session,
        candidates=candidates,
    )
    await _promote_pattern_candidates(
        artifacts=artifacts,
        candidates=candidates,
        candidate_episode_map=persist_result.candidate_episode_map,
        conflict_pattern_ids=persist_result.conflict_pattern_ids,
        session=session,
        category=product_profile.category,
        subcategory=canonical_subcategory or None,
    )
    await _update_procedural_memory(
        artifacts=artifacts,
        candidates=candidates,
        session=session,
        category=product_profile.category,
        subcategory=canonical_subcategory or None,
    )
    _attach_artifact_export_payload(
        artifacts=artifacts,
        candidates=candidates,
        scorecards=scorecards,
        persist_result=persist_result,
        product_id=product_profile.product_id,
        market=country_plan.market,
        category=product_profile.category,
        subcategory=canonical_subcategory or None,
        platform=platform,
        extraction_diagnostics=extraction_diagnostics,
    )
    await update_summary(country_plan.market, session)
    return artifacts


async def _load_related_episodes(
    market: str,
    category: str,
    session: AsyncSession,
) -> list[EpisodeMemoryLite]:
    from sqlalchemy import select

    rows = await session.execute(
        select(CountryEpisodeMemory).where(
            CountryEpisodeMemory.market == market,
            CountryEpisodeMemory.category == category,
        ).order_by(CountryEpisodeMemory.created_at.desc()).limit(10)
    )
    items = []
    for row in rows.scalars().all():
        items.append(
            EpisodeMemoryLite(
                id=row.id,
                market=row.market,
                category=row.category,
                subcategory=row.subcategory,
                memory_type=row.memory_type,
                statement=row.statement,
                confidence=row.confidence,
            )
        )
    return items


async def _load_related_patterns(
    market: str,
    category: str,
    session: AsyncSession,
) -> list[PatternMemoryLite]:
    from sqlalchemy import select

    rows = await session.execute(
        select(CountryPatternMemory).where(
            CountryPatternMemory.market == market,
            CountryPatternMemory.category == category,
        ).order_by(CountryPatternMemory.support_count.desc()).limit(10)
    )
    items = []
    for row in rows.scalars().all():
        items.append(
            PatternMemoryLite(
                id=row.id,
                market=row.market,
                category=row.category,
                subcategory=row.subcategory,
                pattern_type=row.pattern_type,
                scope_key=row.scope_key,
                statement=row.statement,
                confidence=row.confidence,
                support_count=row.support_count,
            )
        )
    return items


async def _persist_decision_artifacts(
    *,
    artifacts: DecisionArtifacts,
    product_id: str,
    platform: str | None,
    session: AsyncSession,
    candidates: list[MemoryCandidate],
) -> PersistResult:
    from sqlalchemy import select

    episode_payload_map = {payload["source_run_id"]: payload for payload in artifacts.episodes_to_insert}

    for payload in artifacts.episodes_to_insert:
        payload = dict(payload)
        payload["product_id"] = product_id
        if platform:
            payload["platform"] = platform
        session.add(CountryEpisodeMemory(**payload))

    for existing_id, candidate_id in artifacts.merges:
        row_result = await session.execute(
            select(CountryEpisodeMemory).where(CountryEpisodeMemory.id == existing_id)
        )
        row = row_result.scalar_one_or_none()
        if row is None:
            continue
        row.novelty_score = max(row.novelty_score or 0.0, 0.5)
        refs = set(json.loads(row.evidence_refs or "[]"))
        refs.add(f"merged:{candidate_id}")
        row.evidence_refs = json.dumps(sorted(refs), ensure_ascii=False)

    await commit_with_retry(session)

    candidate_episode_map: dict[str, int] = {}
    if episode_payload_map:
        inserted_rows = await session.execute(
            select(CountryEpisodeMemory).where(
                CountryEpisodeMemory.product_id == product_id,
                CountryEpisodeMemory.source_run_id.in_(list(episode_payload_map.keys())),
            )
        )
        for row in inserted_rows.scalars().all():
            if row.source_run_id:
                candidate_episode_map[row.source_run_id] = row.id

    conflict_episode_map: dict[str, list[int]] = {}
    conflict_pattern_ids: dict[str, int] = {}
    for payload in artifacts.conflicts_to_insert:
        payload = dict(payload)
        candidate_id = payload.pop("_candidate_id", None)
        pattern_id = payload.get("pattern_id")
        conflicting_ids = []
        if candidate_id and candidate_id in candidate_episode_map:
            conflicting_ids = [candidate_episode_map[candidate_id]]
            conflict_episode_map[candidate_id] = conflicting_ids
        if candidate_id and pattern_id is not None:
            conflict_pattern_ids[candidate_id] = pattern_id
        if conflicting_ids:
            payload["conflicting_episode_ids"] = json.dumps(conflicting_ids, ensure_ascii=False)
        session.add(CountryMemoryConflict(**payload))

    await commit_with_retry(session)
    return PersistResult(
        candidate_episode_map=candidate_episode_map,
        conflict_episode_map=conflict_episode_map,
        conflict_pattern_ids=conflict_pattern_ids,
    )


def _attach_artifact_export_payload(
    *,
    artifacts: DecisionArtifacts,
    candidates: list[MemoryCandidate],
    scorecards: list,
    persist_result: PersistResult,
    product_id: str,
    market: str,
    category: str,
    subcategory: str | None,
    platform: str | None,
    extraction_diagnostics: ExtractionDiagnostics,
) -> None:
    score_map = {item.candidate_id: item for item in scorecards}
    trace_map = {item.candidate_id: item for item in artifacts.traces}
    decision_map = {item.candidate_id: item for item in artifacts.decisions}
    decision_buckets: dict[str, int] = {}
    candidate_records: list[dict] = []

    for candidate in candidates:
        scorecard = score_map.get(candidate.candidate_id)
        trace = trace_map.get(candidate.candidate_id)
        decision = decision_map.get(candidate.candidate_id)
        final_decision = trace.final_decision if trace is not None else "missing_trace"
        decision_buckets[final_decision] = decision_buckets.get(final_decision, 0) + 1
        candidate_records.append(
            {
                "candidate_id": candidate.candidate_id,
                "candidate_type": candidate.candidate_type,
                "canonicalized": True,
                "statement": candidate.statement,
                "market": candidate.market,
                "category": candidate.category,
                "subcategory": candidate.subcategory,
                "platform": candidate.platform,
                "claim_types": candidate.claim_types,
                "asset_types": candidate.asset_types,
                "source_blocks": candidate.source_blocks,
                "evidence_refs": candidate.evidence_refs,
                "scope": candidate.scope,
                "confidence": candidate.confidence,
                "reusable": candidate.reusable,
                "country_specific": candidate.country_specific,
                "supported_by_evidence": candidate.supported_by_evidence,
                "persist_recommendation": candidate.persist_recommendation,
                "scorecard": scorecard.model_dump() if scorecard is not None else None,
                "trace": trace.model_dump() if trace is not None else None,
                "decision": decision.model_dump() if decision is not None else None,
                "persisted_episode_id": persist_result.candidate_episode_map.get(candidate.candidate_id),
                "conflict_pattern_id": persist_result.conflict_pattern_ids.get(candidate.candidate_id),
                "conflicting_episode_ids": persist_result.conflict_episode_map.get(candidate.candidate_id, []),
            }
        )

    artifacts.export_payload = {
        "memory_context": {
            "product_id": product_id,
            "market": market,
            "category": category,
            "subcategory": subcategory,
            "platform": platform,
        },
        "decision_summary": {
            "candidate_count": len(candidates),
            "decision_count": len(artifacts.decisions),
            "trace_count": len(artifacts.traces),
            "episode_insert_count": len(artifacts.episodes_to_insert),
            "merge_count": len(artifacts.merges),
            "conflict_count": len(artifacts.conflicts_to_insert),
            "pattern_candidate_count": len(artifacts.pattern_candidate_ids),
            "trace_only_count": len(artifacts.trace_only_candidate_ids),
            "decision_buckets": decision_buckets,
            "truncated_output": extraction_diagnostics.used_truncated_fallback,
            "warning_message": extraction_diagnostics.warning_message,
            "recovered_candidate_count": extraction_diagnostics.recovered_candidate_count,
        },
        "candidate_records": candidate_records,
    }


async def _promote_pattern_candidates(
    *,
    artifacts: DecisionArtifacts,
    candidates: list[MemoryCandidate],
    candidate_episode_map: dict[str, int],
    conflict_pattern_ids: dict[str, int],
    session: AsyncSession,
    category: str,
    subcategory: str | None,
) -> None:
    if not artifacts.pattern_candidate_ids and not conflict_pattern_ids:
        return

    from sqlalchemy import select

    candidate_map = {item.candidate_id: item for item in candidates}
    for candidate_id in artifacts.pattern_candidate_ids:
        candidate = candidate_map.get(candidate_id)
        if candidate is None:
            continue
        episode_id = candidate_episode_map.get(candidate_id)
        if episode_id is None:
            continue
        scope_key = _build_scope_key(candidate)
        pattern_type = _candidate_to_pattern_type(candidate.candidate_type)
        result = await session.execute(
            select(CountryPatternMemory).where(
                CountryPatternMemory.market == candidate.market,
                CountryPatternMemory.category == category,
                CountryPatternMemory.pattern_type == pattern_type,
                CountryPatternMemory.scope_key == scope_key,
            ).limit(1)
        )
        row = result.scalar_one_or_none()
        if row is None:
            session.add(
                CountryPatternMemory(
                    market=candidate.market,
                    category=category,
                    subcategory=subcategory,
                    pattern_type=pattern_type,
                    scope_key=scope_key,
                    statement=candidate.statement,
                    support_episode_ids=json.dumps([episode_id], ensure_ascii=False),
                    support_count=1,
                    contradiction_count=0,
                    confidence=candidate.confidence,
                    freshness_score=_compute_pattern_freshness(
                        support_count=1,
                        contradiction_count=0,
                    ),
                    last_validated_at=datetime.utcnow(),
                    last_consolidated_at=datetime.utcnow(),
                )
            )
            continue

        existing_support_ids = set(json.loads(row.support_episode_ids or "[]"))
        existing_support_ids.add(episode_id)
        row.statement = candidate.statement
        row.support_episode_ids = json.dumps(sorted(existing_support_ids), ensure_ascii=False)
        row.support_count = len(existing_support_ids)
        row.confidence = candidate.confidence
        row.last_validated_at = datetime.utcnow()
        row.last_consolidated_at = datetime.utcnow()
        row.freshness_score = _compute_pattern_freshness(
            support_count=row.support_count,
            contradiction_count=row.contradiction_count or 0,
        )

    if conflict_pattern_ids:
        for pattern_id in set(conflict_pattern_ids.values()):
            result = await session.execute(
                select(CountryPatternMemory).where(CountryPatternMemory.id == pattern_id).limit(1)
            )
            row = result.scalar_one_or_none()
            if row is None:
                continue
            row.last_validated_at = datetime.utcnow()
            row.last_consolidated_at = datetime.utcnow()

    await commit_with_retry(session)
    await recompute_pattern_conflict_stats(
        session,
        pattern_ids=list(set(conflict_pattern_ids.values())),
    )


async def _update_procedural_memory(
    *,
    artifacts: DecisionArtifacts,
    candidates: list[MemoryCandidate],
    session: AsyncSession,
    category: str,
    subcategory: str | None,
) -> None:
    procedural_candidates = [
        candidate
        for candidate in candidates
        if candidate.candidate_type == "procedural_hint"
        and candidate.candidate_id in {d.candidate_id for d in artifacts.decisions if d.target_layer == "procedural"}
    ]
    if not procedural_candidates:
        return

    market = procedural_candidates[0].market
    if subcategory:
        scoped_candidates = [
            candidate
            for candidate in procedural_candidates
            if (candidate.scope or {}).get("product_family") in {subcategory, None, ""}
            and (not candidate.subcategory or candidate.subcategory == subcategory)
        ]
    else:
        scoped_candidates = procedural_candidates
    if not scoped_candidates:
        return

    await _upsert_procedural_layer(
        market=market,
        category=category,
        subcategory=subcategory,
        candidates=scoped_candidates,
        session=session,
    )


async def _upsert_procedural_layer(
    *,
    market: str,
    category: str,
    subcategory: str | None,
    candidates: list[MemoryCandidate],
    session: AsyncSession,
) -> None:
    from sqlalchemy import select

    result = await session.execute(
        select(CountryProceduralMemory).where(
            CountryProceduralMemory.market == market,
            CountryProceduralMemory.category == category,
            CountryProceduralMemory.subcategory == subcategory,
        ).limit(1)
    )
    row = result.scalar_one_or_none()
    existing_checklist = json.loads(row.checklist_json or "[]") if row is not None and row.checklist_json else []
    existing_order = json.loads(row.preferred_reasoning_order or "[]") if row is not None and row.preferred_reasoning_order else []
    existing_triggers = json.loads(row.high_risk_triggers or "[]") if row is not None and row.high_risk_triggers else []

    checklist = _merge_unique_texts(
        existing_checklist,
        [_procedural_check_item(candidate.statement) for candidate in candidates if _procedural_check_item(candidate.statement)],
        limit=6,
    )
    order = _merge_unique_texts(
        existing_order,
        [_candidate_reasoning_label(candidate) for candidate in candidates],
        limit=4,
    )
    triggers = _merge_unique_texts(
        existing_triggers,
        [trigger for candidate in candidates for trigger in candidate.claim_types[:2]],
        limit=6,
    )

    if row is None:
        session.add(
            CountryProceduralMemory(
                market=market,
                category=category,
                subcategory=subcategory,
                checklist_json=json.dumps(checklist, ensure_ascii=False),
                preferred_reasoning_order=json.dumps(order, ensure_ascii=False),
                high_risk_triggers=json.dumps(triggers, ensure_ascii=False),
                last_updated=datetime.utcnow(),
            )
        )
    else:
        row.checklist_json = json.dumps(checklist, ensure_ascii=False)
        row.preferred_reasoning_order = json.dumps(order, ensure_ascii=False)
        row.high_risk_triggers = json.dumps(triggers, ensure_ascii=False)
        row.last_updated = datetime.utcnow()

    await commit_with_retry(session)


def _candidate_to_pattern_type(candidate_type: str) -> str:
    if candidate_type in {"positioning_rule"}:
        return "positioning"
    if candidate_type in {"risk_pattern", "claim_rule", "asset_preference", "counterexample"}:
        return "risk"
    if candidate_type in {"procedural_hint"}:
        return "procedural"
    return "content"


def _build_scope_key(candidate: MemoryCandidate) -> str:
    scope = candidate.scope or {}
    claim_key = ",".join(candidate.claim_types[:2]) if candidate.claim_types else "none"
    asset_key = ",".join(candidate.asset_types[:2]) if candidate.asset_types else "none"
    platform_key = candidate.platform or "none"
    family_key = str(scope.get("product_family") or candidate.subcategory or "none")
    function_tags = scope.get("function_tags") or []
    if not isinstance(function_tags, list):
        function_tags = []
    use_case_tags = scope.get("use_case_tags") or []
    if not isinstance(use_case_tags, list):
        use_case_tags = []
    function_key = ",".join(str(item) for item in function_tags[:2]) if function_tags else "none"
    use_case_key = ",".join(str(item) for item in use_case_tags[:2]) if use_case_tags else "none"
    return f"{candidate.market}|{platform_key}|{candidate.category}|{family_key}|{claim_key}|{asset_key}|{function_key}|{use_case_key}"


def _candidate_reasoning_label(candidate: MemoryCandidate) -> str:
    if candidate.claim_types:
        return f"claim:{candidate.claim_types[0]}"
    if candidate.asset_types:
        return f"asset:{candidate.asset_types[0]}"
    return candidate.candidate_type


def _merge_unique_texts(existing: list[str], incoming: list[str], *, limit: int) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in existing + incoming:
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        merged.append(normalized)
        if len(merged) >= limit:
            break
    return merged


def _procedural_check_item(statement: str) -> str:
    text = statement.strip()
    if not text:
        return ""
    if not text.startswith("优先检查"):
        text = f"优先检查{text}"
    return text[:72] + "…" if len(text) > 72 else text


def _compute_pattern_freshness(*, support_count: int, contradiction_count: int) -> float:
    return compute_pattern_base_freshness(
        support_count=support_count,
        contradiction_count=contradiction_count,
    )
