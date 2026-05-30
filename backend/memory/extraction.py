"""
Memory extraction pipeline:
1. Build MemoryExtractionInput from current structured outputs
2. Ask the LLM to extract bounded MemoryCandidate items
3. Post-process candidates with stable IDs
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Iterable

from pydantic import BaseModel, Field

from backend.schemas.country import CompetitorInsights, CountryLaunchPlan, TrendMatch
from backend.schemas.memory import (
    CompetitorSource,
    ContentStrategySource,
    MemoryCandidate,
    MemoryCandidateType,
    MemoryExtractionInput,
    MemoryTimeSensitivity,
    PositioningSource,
    RiskSource,
    TrendSource,
    MemoryConfidence,
)
from backend.skills.memory_candidate_type_classifier import (
    run as run_memory_candidate_type_classifier,
)
from backend.skills.memory_extraction import (
    MemoryCandidateRawDraft,
    MemoryCandidateRawDraftList,
    MemoryExtractionSkillInput,
    run as run_memory_extraction_skill,
)
from backend.schemas.product import ProductProfile

logger = logging.getLogger(__name__)

DEFAULT_CANDIDATE_COUNT = 6
MAX_CANDIDATE_COUNT = 8
MAX_SOURCE_ITEMS = 4
MAX_TEXT_CHARS = 180
MAX_SCRIPT_CHARS = 220
ALLOWED_SOURCE_BLOCKS = {
    "positioning_source",
    "risk_source",
    "trend_source",
    "competitor_source",
    "content_strategy_source",
}
CANDIDATE_TYPE_LIMITS = {
    "positioning_rule": 1,
    "audience_preference": 1,
    "risk_pattern": 1,
    "claim_rule": 1,
    "asset_preference": 1,
    "competition_pattern": 1,
    "content_preference": 1,
    "procedural_hint": 1,
    "counterexample": 1,
}


class _TypedMemoryCandidateDraft(BaseModel):
    candidate_type: MemoryCandidateType
    statement: str
    market: str
    platform: str | None = None
    category: str
    subcategory: str | None = None
    claim_types: list[str] = Field(default_factory=list)
    asset_types: list[str] = Field(default_factory=list)
    source_blocks: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    reusable: bool
    country_specific: bool
    supported_by_evidence: bool
    scope: dict = Field(default_factory=dict)
    time_sensitivity: MemoryTimeSensitivity
    confidence: MemoryConfidence
    persist_recommendation: bool


@dataclass
class ExtractionDiagnostics:
    used_truncated_fallback: bool = False
    warning_message: str = ""
    recovered_candidate_count: int = 0


def build_memory_extraction_input(
    *,
    product_profile: ProductProfile,
    country_plan: CountryLaunchPlan,
    platform: str | None = None,
    subcategory: str | None = None,
    trend_matches: list[TrendMatch] | None = None,
    competitor_insights: CompetitorInsights | None = None,
) -> MemoryExtractionInput:
    return MemoryExtractionInput(
        market=country_plan.market,
        platform=platform,
        category=product_profile.category,
        subcategory=subcategory or getattr(product_profile, "subcategory", None) or None,
        product_family=getattr(product_profile, "product_family", None),
        product_family_secondary=list(getattr(product_profile, "product_family_secondary", []) or []),
        function_tags=list(getattr(product_profile, "function_tags", []) or []),
        use_case_tags=list(getattr(product_profile, "use_case_tags", []) or []),
        product_profile=product_profile,
        positioning_source=PositioningSource(
            primary_positioning=country_plan.primary_positioning,
            target_customer=country_plan.target_customer,
            top_selling_points=country_plan.top_selling_points,
        ),
        risk_source=RiskSource(
            cultural_risks=country_plan.cultural_risks,
            required_asset_changes=country_plan.required_asset_changes,
            product_adjustment_suggestions=country_plan.product_adjustment_suggestions,
        ),
        trend_source=TrendSource(
            trend_matches=trend_matches if trend_matches is not None else country_plan.trend_matches
        ),
        competitor_source=CompetitorSource(
            competitor_insights=competitor_insights if competitor_insights is not None else country_plan.competitor_insights
        ),
        content_strategy_source=ContentStrategySource(
            listing_title=country_plan.listing_title,
            listing_bullets=country_plan.listing_bullets,
            ad_keywords=country_plan.ad_keywords,
            short_video_script=country_plan.short_video_script,
        ),
        evidence_source=country_plan.evidence,
    )


async def extract_candidates(
    memory_input: MemoryExtractionInput,
    target_count: int = DEFAULT_CANDIDATE_COUNT,
    max_count: int = MAX_CANDIDATE_COUNT,
) -> tuple[list[MemoryCandidate], ExtractionDiagnostics]:
    bounded_target = min(max(target_count, 1), max_count)
    evidence_index = _build_evidence_index(memory_input)
    skill_input = _build_skill_input(memory_input, evidence_index, bounded_target, max_count)
    diagnostics = ExtractionDiagnostics()

    try:
        output = await run_memory_extraction_skill(skill_input)
    except Exception as exc:
        recovered_output = _recover_truncated_output(str(exc))
        if recovered_output is None:
            raise
        output = recovered_output
        diagnostics.used_truncated_fallback = True
        diagnostics.recovered_candidate_count = len(output.memory_candidates[:max_count])
        diagnostics.warning_message = (
            f"模型输出过长被截断，已保留前 {diagnostics.recovered_candidate_count} 条可解析经验。"
        )
        logger.warning(
            "[%s] memory extraction recovered from truncated output: %d candidates kept",
            memory_input.market,
            diagnostics.recovered_candidate_count,
        )

    typed_drafts = await _classify_candidate_types(memory_input, output.memory_candidates)
    candidates: list[MemoryCandidate] = []
    valid_evidence_ids = {eid for eid, _ in evidence_index}
    for idx, draft in enumerate(typed_drafts[:max_count], start=1):
        candidate_id = _make_candidate_id(memory_input.market, memory_input.category, draft.statement, idx)
        claim_types = _normalize_text_list(draft.claim_types, limit=3)
        asset_types = _normalize_text_list(draft.asset_types, limit=3)
        source_blocks = _normalize_source_blocks(draft.source_blocks)
        evidence_refs = _normalize_evidence_refs(draft.evidence_refs, valid_evidence_ids)
        candidates.append(
            MemoryCandidate(
                candidate_id=candidate_id,
                candidate_type=draft.candidate_type,
                statement=_normalize_text(draft.statement),
                market=memory_input.market,
                platform=memory_input.platform,
                category=memory_input.category,
                subcategory=memory_input.subcategory,
                claim_types=claim_types,
                asset_types=asset_types,
                source_blocks=source_blocks,
                evidence_refs=evidence_refs,
                reusable=draft.reusable,
                country_specific=draft.country_specific,
                supported_by_evidence=draft.supported_by_evidence and bool(evidence_refs),
                scope=_normalize_scope(draft.scope),
                time_sensitivity=draft.time_sensitivity,
                confidence=draft.confidence,
                persist_recommendation=draft.persist_recommendation,
            )
        )

    candidates = _dedupe_and_limit_candidates(candidates, max_count=max_count)
    logger.info("[%s] extracted %d memory candidates", memory_input.market, len(candidates))
    if diagnostics.used_truncated_fallback:
        diagnostics.recovered_candidate_count = len(candidates)
    return candidates, diagnostics


async def _classify_candidate_types(
    memory_input: MemoryExtractionInput,
    raw_drafts: list[MemoryCandidateRawDraft],
) -> list[_TypedMemoryCandidateDraft]:
    if not raw_drafts:
        return []
    output = await run_memory_candidate_type_classifier(
        market=memory_input.market,
        category=memory_input.category,
        subcategory=memory_input.subcategory,
        product_family=memory_input.product_family,
        function_tags=[str(item) for item in memory_input.function_tags],
        candidates=raw_drafts,
    )
    labels_by_index = {item.row_index: item.candidate_type for item in output.labels}
    typed_drafts: list[_TypedMemoryCandidateDraft] = []
    for idx, draft in enumerate(raw_drafts, start=1):
        candidate_type = labels_by_index.get(idx) or _fallback_candidate_type(draft)
        typed_drafts.append(
            _TypedMemoryCandidateDraft(
                candidate_type=candidate_type,
                **draft.model_dump(),
            )
        )
    return typed_drafts


def _recover_truncated_output(error_text: str) -> MemoryCandidateRawDraftList | None:
    if "max_tokens length limit" not in error_text and "finish_reason='length'" not in error_text:
        return None

    best_drafts: list[MemoryCandidateRawDraft] = []
    for content in _extract_partial_contents(error_text):
        drafts: list[MemoryCandidateRawDraft] = []
        for obj_text in _extract_candidate_object_texts(content):
            try:
                payload = json.loads(obj_text)
                drafts.append(MemoryCandidateRawDraft.model_validate(payload))
            except Exception:
                continue
        if len(drafts) > len(best_drafts):
            best_drafts = drafts

    if not best_drafts:
        return None
    return MemoryCandidateRawDraftList(memory_candidates=best_drafts)


def _extract_partial_contents(error_text: str) -> list[str]:
    matches = re.finditer(
        r"message=ChatCompletionMessage\(content=(?P<content>'.*?'), refusal=",
        error_text,
        re.DOTALL,
    )
    contents: list[str] = []
    for match in matches:
        try:
            content = ast.literal_eval(match.group("content"))
        except Exception:
            continue
        if content:
            contents.append(content)
    return contents


def _extract_candidate_object_texts(content: str) -> list[str]:
    anchor = content.find('"memory_candidates"')
    if anchor < 0:
        return []
    list_start = content.find("[", anchor)
    if list_start < 0:
        return []

    objects: list[str] = []
    depth = 0
    obj_start = -1
    in_string = False
    escape = False

    for index in range(list_start, len(content)):
        ch = content[index]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
            continue

        if ch == "{":
            if depth == 0:
                obj_start = index
            depth += 1
            continue

        if ch == "}":
            if depth == 0:
                continue
            depth -= 1
            if depth == 0 and obj_start >= 0:
                objects.append(content[obj_start:index + 1])
                obj_start = -1
            continue

        if ch == "]" and depth == 0:
            break

    return objects


def _build_evidence_index(memory_input: MemoryExtractionInput) -> list[tuple[str, str]]:
    evidence_items: list[tuple[str, str]] = []
    for idx, item in enumerate(memory_input.evidence_source, start=1):
        evidence_items.append(
            (
                f"ev_{idx}",
                f"type={item.type}; source={item.source}; confidence={item.confidence}; content={item.content}",
            )
        )
    return evidence_items


def _build_skill_input(
    memory_input: MemoryExtractionInput,
    evidence_index: Iterable[tuple[str, str]],
    target_count: int,
    max_count: int,
) -> MemoryExtractionSkillInput:
    evidence_text = "\n".join(f"- {eid}: {text}" for eid, text in evidence_index) or "- none"
    competitor = memory_input.competitor_source.competitor_insights
    competitor_text = "None"
    if competitor is not None:
        competitor_text = (
            f"purchase_motivations={_compact_list(competitor.purchase_motivations, limit=3)}\n"
            f"common_complaints={_compact_list(competitor.common_complaints, limit=3)}\n"
            f"decision_barriers={_compact_list(competitor.decision_barriers, limit=3)}\n"
            f"differentiation_opportunities={_compact_list(competitor.differentiation_opportunities, limit=3)}"
        )
    trend_text = "\n".join(
        f"- keyword={_truncate_text(item.keyword, 32)} | relevance={item.relevance_level} | growth={item.growth_signal} | fit={item.cultural_fit_level} | reason={_truncate_text(item.relevance_reason, 72)}"
        for item in list(memory_input.trend_source.trend_matches)[:MAX_SOURCE_ITEMS]
    ) or "- none"
    cultural_risks_text = "\n".join(
        f"- [{getattr(item, 'severity', 'medium')}] {_truncate_text(item.description, 80)} | action={_truncate_text(getattr(item, 'action', ''), 72)}"
        for item in memory_input.risk_source.cultural_risks[:MAX_SOURCE_ITEMS]
    ) or "- none"
    asset_changes_text = _compact_list(memory_input.risk_source.required_asset_changes, limit=MAX_SOURCE_ITEMS)
    adjustment_text = _compact_list(memory_input.risk_source.product_adjustment_suggestions, limit=MAX_SOURCE_ITEMS)
    selling_points_text = _compact_list(memory_input.positioning_source.top_selling_points, limit=MAX_SOURCE_ITEMS)
    bullets_text = _compact_list(memory_input.content_strategy_source.listing_bullets, limit=MAX_SOURCE_ITEMS)
    keywords_text = _compact_list(memory_input.content_strategy_source.ad_keywords, limit=MAX_SOURCE_ITEMS + 2)
    script_text = _truncate_text(str(memory_input.content_strategy_source.short_video_script), MAX_SCRIPT_CHARS)

    return MemoryExtractionSkillInput(
        memory_input=memory_input,
        evidence_text=evidence_text,
        positioning_text=(
            f"- primary_positioning: {_truncate_text(memory_input.positioning_source.primary_positioning, MAX_TEXT_CHARS)}\n"
            f"- target_customer: {_truncate_text(memory_input.positioning_source.target_customer, MAX_TEXT_CHARS)}\n"
            f"- top_selling_points: {selling_points_text}"
        ),
        risk_text=(
            f"- cultural_risks:\n{cultural_risks_text}\n"
            f"- required_asset_changes: {asset_changes_text}\n"
            f"- product_adjustment_suggestions: {adjustment_text}"
        ),
        trend_text=trend_text,
        competitor_text=competitor_text,
        content_text=(
            f"- listing_title: {_truncate_text(memory_input.content_strategy_source.listing_title, MAX_TEXT_CHARS)}\n"
            f"- listing_bullets: {bullets_text}\n"
            f"- ad_keywords: {keywords_text}\n"
            f"- short_video_script: {script_text}"
        ),
        target_count=target_count,
        max_count=max_count,
    )


def _make_candidate_id(market: str, category: str, statement: str, idx: int) -> str:
    raw = f"{market}|{category}|{idx}|{statement.strip()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"cand_{digest}"


def _truncate_text(value: str, max_chars: int) -> str:
    text = _normalize_text(value)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def _compact_list(values: list[str], *, limit: int) -> list[str]:
    items: list[str] = []
    for value in values[:limit]:
        text = _truncate_text(str(value), MAX_TEXT_CHARS)
        if text:
            items.append(text)
    return items


def _normalize_text(value: str) -> str:
    return " ".join((value or "").split())


def _normalize_text_list(values: list[str], *, limit: int) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = _normalize_text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        items.append(normalized)
        if len(items) >= limit:
            break
    return items


def _normalize_source_blocks(values: list[str]) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = _normalize_text(value)
        if normalized not in ALLOWED_SOURCE_BLOCKS or normalized in seen:
            continue
        seen.add(normalized)
        items.append(normalized)
    return items


def _normalize_evidence_refs(values: list[str], valid_evidence_ids: set[str]) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = _normalize_text(value)
        if normalized not in valid_evidence_ids or normalized in seen:
            continue
        seen.add(normalized)
        items.append(normalized)
    return items


def _normalize_scope(scope: dict) -> dict:
    normalized_scope: dict = {}
    for key, value in (scope or {}).items():
        key_text = _normalize_text(str(key))
        if not key_text:
            continue
        if isinstance(value, str):
            value_text = _normalize_text(value)
            if value_text:
                normalized_scope[key_text] = value_text
            continue
        if isinstance(value, list):
            list_value = _normalize_text_list([str(item) for item in value], limit=5)
            if list_value:
                normalized_scope[key_text] = list_value
            continue
        if value is not None:
            normalized_scope[key_text] = value
    return normalized_scope


def _fallback_candidate_type(draft: MemoryCandidateRawDraft) -> MemoryCandidateType:
    source_set = set(draft.source_blocks)
    statement = _normalize_text(draft.statement)
    if "检查" in statement or "先看" in statement or "优先看" in statement:
        return "procedural_hint"
    if "不要" in statement or "避免" in statement or "需补充" in statement or "必须说明" in statement:
        return "claim_rule"
    if "风险" in statement or "误解" in statement or "投诉" in statement or "退货" in statement:
        return "risk_pattern"
    if "competitor_source" in source_set:
        return "competition_pattern"
    if "content_strategy_source" in source_set:
        return "content_preference"
    if "risk_source" in source_set and any(token in statement for token in ["图片", "模特", "视频", "主图"]):
        return "asset_preference"
    if "positioning_source" in source_set and any(token in statement for token in ["人群", "用户", "家长", "妈妈", "通勤"]):
        return "audience_preference"
    if "risk_source" in source_set:
        return "risk_pattern"
    return "positioning_rule"


def _dedupe_and_limit_candidates(candidates: list[MemoryCandidate], *, max_count: int) -> list[MemoryCandidate]:
    deduped: list[MemoryCandidate] = []
    seen_keys: set[tuple[str, str, str]] = set()
    type_counts: dict[str, int] = {}
    for candidate in candidates:
        statement_key = _normalize_text(candidate.statement).lower()
        dedupe_key = (
            candidate.candidate_type,
            candidate.subcategory or "",
            statement_key,
        )
        if dedupe_key in seen_keys:
            continue
        limit = CANDIDATE_TYPE_LIMITS.get(candidate.candidate_type, 1)
        current_count = type_counts.get(candidate.candidate_type, 0)
        if current_count >= limit:
            continue
        seen_keys.add(dedupe_key)
        type_counts[candidate.candidate_type] = current_count + 1
        deduped.append(candidate)
        if len(deduped) >= max_count:
            break
    return deduped
