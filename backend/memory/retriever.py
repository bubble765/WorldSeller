"""
Memory retriever for the new memory stack:
- summary surface from country_expert_summary
- procedural hints from country_procedural_memory
- episodic recall from country_episode_memory
- optional knowledge-base recall from ChromaDB
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime

import chromadb
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    CountryEpisodeMemory,
    CountryExpertSummary,
    CountryPatternMemory,
    CountryProceduralMemory,
)
from backend.knowledge.chroma_service import semantic_search
from backend.utils.product_facets import (
    build_product_signature,
    infer_function_tags_from_text,
    infer_signature_from_text,
    signatures_conflict,
)

logger = logging.getLogger(__name__)

MAX_SUMMARY_CHARS = 220
MAX_PROCEDURAL_CHARS = 260
MAX_PATTERN_CHARS = 320
MAX_EPISODIC_CHARS = 240
MAX_CHROMA_CHARS = 420
MIN_PATTERN_RETRIEVAL_SCORE = 0.82
MIN_EPISODIC_RETRIEVAL_SCORE = 0.72


@dataclass
class MemoryContext:
    summary_text: str = ""
    procedural_text: str = ""
    pattern_cards: list[str] = field(default_factory=list)
    episodic_cards: list[str] = field(default_factory=list)
    kb_reference_text: str = ""

    def as_markdown(self) -> str:
        parts: list[str] = []
        if self.procedural_text:
            parts.append(self.procedural_text)
        if self.pattern_cards:
            parts.append("## 相关长期模式\n" + "\n".join(self.pattern_cards))
        if self.episodic_cards:
            parts.append("## 相关历史经验\n" + "\n".join(self.episodic_cards))
        if self.summary_text:
            parts.append(self.summary_text)
        if self.kb_reference_text:
            parts.append(self.kb_reference_text)
        return "\n\n".join(parts)

    def as_skill_markdown(self) -> str:
        parts: list[str] = []
        if self.procedural_text:
            parts.append(self.procedural_text)
        if self.summary_text:
            parts.append(self.summary_text)
        return "\n\n".join(parts)


@dataclass
class RankedPatternCard:
    score: float
    item: CountryPatternMemory
    card: str
    scope_key: str
    intent_key: str


@dataclass
class RankedEpisodeCard:
    score: float
    item: CountryEpisodeMemory
    card: str
    scope_key: str
    intent_key: str


async def retrieve_memory_context(
    market: str,
    category: str,
    session: AsyncSession,
    chroma_client: chromadb.PersistentClient,
    *,
    product_title: str = "",
    subcategory: str | None = None,
    product_family: str | None = None,
    product_family_secondary: list[str] | None = None,
    claim_types: list[str] | None = None,
    asset_types: list[str] | None = None,
    function_tags: list[str] | None = None,
    use_case_tags: list[str] | None = None,
    core_functions: list[str] | None = None,
    visual_features: list[str] | None = None,
    platform: str | None = None,
) -> MemoryContext:
    summary_text = await _get_summary_section(
        market=market,
        category=category,
        product_title=product_title,
        subcategory=subcategory,
        product_family=product_family,
        function_tags=function_tags or [],
        use_case_tags=use_case_tags or [],
        core_functions=core_functions or [],
        visual_features=visual_features or [],
        session=session,
    )
    procedural_text = await _get_procedural_section(
        market=market,
        category=category,
        product_title=product_title,
        subcategory=product_family or subcategory,
        product_family=product_family,
        function_tags=function_tags or [],
        use_case_tags=use_case_tags or [],
        core_functions=core_functions or [],
        visual_features=visual_features or [],
        session=session,
    )
    pattern_cards = await _get_pattern_cards(
        market=market,
        category=category,
        product_title=product_title,
        subcategory=subcategory,
        product_family=product_family,
        product_family_secondary=product_family_secondary or [],
        claim_types=claim_types or [],
        asset_types=asset_types or [],
        function_tags=function_tags or [],
        use_case_tags=use_case_tags or [],
        core_functions=core_functions or [],
        visual_features=visual_features or [],
        platform=platform,
        session=session,
    )
    episodic_cards = await _get_episodic_cards(
        market=market,
        category=category,
        product_title=product_title,
        subcategory=subcategory,
        product_family=product_family,
        product_family_secondary=product_family_secondary or [],
        claim_types=claim_types or [],
        asset_types=asset_types or [],
        function_tags=function_tags or [],
        use_case_tags=use_case_tags or [],
        core_functions=core_functions or [],
        visual_features=visual_features or [],
        platform=platform,
        session=session,
    )
    kb_reference_text = await _get_chroma_section(
        market=market,
        category=category,
        subcategory=subcategory,
        product_family=product_family,
        claim_types=claim_types or [],
        asset_types=asset_types or [],
        function_tags=function_tags or [],
        use_case_tags=use_case_tags or [],
        platform=platform,
        chroma_client=chroma_client,
    )

    return MemoryContext(
        summary_text=summary_text,
        procedural_text=procedural_text,
        pattern_cards=pattern_cards,
        episodic_cards=episodic_cards,
        kb_reference_text=kb_reference_text,
    )


async def _get_summary_section(
    market: str,
    category: str,
    product_title: str,
    subcategory: str | None,
    product_family: str | None,
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    session: AsyncSession,
) -> str:
    try:
        result = await session.execute(
            select(CountryExpertSummary).where(CountryExpertSummary.market == market)
        )
        row = result.scalar_one_or_none()
        if not row or row.analysis_count == 0:
            return ""

        top_patterns = json.loads((row.top_patterns or "[]") if row.top_patterns else "[]")
        if not top_patterns and row.top_insights:
            top_patterns = json.loads(row.top_insights or "[]")
        category_patterns = json.loads((row.category_patterns or "{}") if row.category_patterns else "{}")
        scoped_summaries = json.loads((row.scoped_summaries or "{}") if getattr(row, "scoped_summaries", None) else "{}")
        risk_summary = row.risk_summary or row.common_risk_summary or ""

        lines = ["## Heads-up"]
        scoped_summary = _pick_scoped_summary(
            scoped_summaries,
            category=category,
            subcategory=subcategory,
            product_family=product_family,
        )
        if scoped_summary:
            scoped_top_patterns = [
                str(item).strip()
                for item in scoped_summary.get("top_patterns", [])
                if str(item).strip()
            ]
            scoped_risk_summary = str(scoped_summary.get("risk_summary", "") or "").strip()
            scoped_text = " ".join([*scoped_top_patterns[:2], scoped_risk_summary])
            if not _summary_pattern_matches_context(
                scoped_text,
                product_title=product_title,
                product_family=product_family,
                function_tags=function_tags,
                use_case_tags=use_case_tags,
                core_functions=core_functions,
                visual_features=visual_features,
            ):
                scoped_summary = None
                scoped_top_patterns = []
                scoped_risk_summary = ""
        if scoped_summary:
            if scoped_top_patterns:
                lines.append(f"- {scoped_top_patterns[0]}")
            if scoped_risk_summary and (not scoped_top_patterns or scoped_risk_summary != scoped_top_patterns[0]):
                lines.append(f"- 风险摘要：{scoped_risk_summary}")
        else:
            category_specific_pattern = category_patterns.get(category)
            if category_specific_pattern and not product_family:
                lines.append(f"- {category_specific_pattern}")
            elif top_patterns and not product_family:
                filtered_top = [
                    item for item in top_patterns
                    if _summary_pattern_matches_context(
                        item,
                        product_title=product_title,
                        product_family=product_family,
                        function_tags=function_tags,
                        use_case_tags=use_case_tags,
                        core_functions=core_functions,
                        visual_features=visual_features,
                    )
                ]
                if filtered_top:
                    lines.append(f"- {filtered_top[0]}")
            if risk_summary and (not top_patterns or risk_summary != top_patterns[0]) and not product_family:
                lines.append(f"- 风险摘要：{risk_summary}")

        if len(lines) <= 1:
            return ""

        text = "\n".join(lines)
        return _truncate(text, MAX_SUMMARY_CHARS)
    except Exception as exc:
        logger.warning("Failed to read summary for market=%s: %s", market, exc)
        return ""


async def _get_procedural_section(
    market: str,
    category: str,
    product_title: str,
    subcategory: str | None,
    product_family: str | None,
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    session: AsyncSession,
) -> str:
    try:
        items: list[CountryProceduralMemory] = []
        if subcategory:
            scoped_rows = await session.execute(
                select(CountryProceduralMemory).where(
                    CountryProceduralMemory.market == market,
                    CountryProceduralMemory.category == category,
                    CountryProceduralMemory.subcategory == subcategory,
                ).order_by(CountryProceduralMemory.last_updated.desc()).limit(3)
            )
            items = scoped_rows.scalars().all()
        if not items:
            fallback_rows = await session.execute(
                select(CountryProceduralMemory).where(
                    CountryProceduralMemory.market == market,
                    CountryProceduralMemory.category == category,
                    CountryProceduralMemory.subcategory.is_(None),
                ).order_by(CountryProceduralMemory.last_updated.desc()).limit(3)
            )
            items = fallback_rows.scalars().all()
        if not items:
            return ""

        items = [
            item
            for item in items
            if _procedural_matches_context(
                item=item,
                product_title=product_title,
                product_family=product_family,
                function_tags=function_tags,
                use_case_tags=use_case_tags,
                core_functions=core_functions,
                visual_features=visual_features,
            )
        ]
        if not items:
            return ""

        lines = ["## 分析顺序提示"]
        total_chars = len(lines[0])
        for item in items[:1]:
            order = json.loads(item.preferred_reasoning_order or "[]")
            checklist = json.loads(item.checklist_json or "[]")
            triggers = json.loads(item.high_risk_triggers or "[]")
            scope_label = _procedural_scope_label(item=item)
            block_lines = [f"**适用范围：** {scope_label}"]
            if order:
                block_lines.append(f"**优先顺序：** {' / '.join(order)}")
            if checklist:
                block_lines.append("**检查清单：** " + "；".join(checklist[:5]))
            if triggers:
                block_lines.append("**高风险触发器：** " + "；".join(triggers[:5]))
            block = "\n".join(block_lines)
            if total_chars + len(block) > MAX_PROCEDURAL_CHARS and len(lines) > 1:
                break
            lines.append(block)
            total_chars += len(block)
            break

        return _truncate("\n".join(lines), MAX_PROCEDURAL_CHARS)
    except Exception as exc:
        logger.warning(
            "Failed to read procedural memory for market=%s category=%s subcategory=%s: %s",
            market,
            category,
            subcategory,
            exc,
        )
        return ""


async def _get_episodic_cards(
    *,
    market: str,
    category: str,
    product_title: str,
    subcategory: str | None,
    product_family: str | None,
    product_family_secondary: list[str],
    claim_types: list[str],
    asset_types: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    platform: str | None,
    session: AsyncSession,
    top_k: int = 5,
) -> list[str]:
    try:
        rows = await session.execute(
            select(CountryEpisodeMemory).where(
                CountryEpisodeMemory.market == market,
                CountryEpisodeMemory.category == category,
            ).order_by(CountryEpisodeMemory.created_at.desc()).limit(25)
        )
        memories = rows.scalars().all()
        ranked: list[RankedEpisodeCard] = []
        for item in memories:
            score = _episodic_score(
                item=item,
                category=category,
                subcategory=subcategory,
                product_family=product_family,
                product_family_secondary=product_family_secondary,
                claim_types=claim_types,
                asset_types=asset_types,
                function_tags=function_tags,
                use_case_tags=use_case_tags,
                product_title=product_title,
                core_functions=core_functions,
                visual_features=visual_features,
                platform=platform,
            )
            if score <= 0:
                continue
            ranked.append(
                RankedEpisodeCard(
                    score=score,
                    item=item,
                    card=_build_episode_card(item=item, score=score),
                    scope_key=_episode_scope_key(item=item),
                    intent_key=_episode_intent_key(item=item),
                )
            )
        ranked = _memory_aware_rerank(ranked, top_k=top_k)

        cards: list[str] = []
        total_chars = 0
        for entry in ranked:
            if entry.score < MIN_EPISODIC_RETRIEVAL_SCORE:
                continue
            card = entry.card
            if total_chars + len(card) > MAX_EPISODIC_CHARS:
                break
            cards.append(card)
            total_chars += len(card)
            if len(cards) >= 1:
                break
        return cards
    except Exception as exc:
        logger.warning("Failed to read episodic memories for market=%s category=%s: %s", market, category, exc)
        return []


async def _get_pattern_cards(
    *,
    market: str,
    category: str,
    product_title: str,
    subcategory: str | None,
    product_family: str | None,
    product_family_secondary: list[str],
    claim_types: list[str],
    asset_types: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    platform: str | None,
    session: AsyncSession,
    top_k: int = 5,
) -> list[str]:
    try:
        rows = await session.execute(
            select(CountryPatternMemory).where(
                CountryPatternMemory.market == market,
                CountryPatternMemory.category.in_([category, None]),
            ).order_by(
                CountryPatternMemory.freshness_score.desc(),
                CountryPatternMemory.support_count.desc(),
                CountryPatternMemory.contradiction_count.asc(),
                CountryPatternMemory.last_validated_at.desc(),
            ).limit(25)
        )
        patterns = rows.scalars().all()
        ranked: list[RankedPatternCard] = []
        for item in patterns:
            score = _pattern_score(
                item=item,
                category=category,
                subcategory=subcategory,
                product_family=product_family,
                product_family_secondary=product_family_secondary,
                claim_types=claim_types,
                asset_types=asset_types,
                function_tags=function_tags,
                use_case_tags=use_case_tags,
                product_title=product_title,
                core_functions=core_functions,
                visual_features=visual_features,
                platform=platform,
            )
            if score <= 0:
                continue
            ranked.append(
                RankedPatternCard(
                    score=score,
                    item=item,
                    card=_build_pattern_card(item=item, score=score),
                    scope_key=_pattern_scope_key(item=item),
                    intent_key=_pattern_intent_key(item=item),
                )
            )
        ranked = _memory_aware_rerank(ranked, top_k=top_k)

        cards: list[str] = []
        total_chars = 0
        for entry in ranked:
            if entry.score < MIN_PATTERN_RETRIEVAL_SCORE:
                continue
            card = entry.card
            if total_chars + len(card) > MAX_PATTERN_CHARS:
                break
            cards.append(card)
            total_chars += len(card)
            if len(cards) >= 1:
                break
        return cards
    except Exception as exc:
        logger.warning("Failed to read pattern memories for market=%s category=%s: %s", market, category, exc)
        return []


def _episodic_score(
    *,
    item: CountryEpisodeMemory,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    product_family_secondary: list[str],
    claim_types: list[str],
    asset_types: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    product_title: str,
    core_functions: list[str],
    visual_features: list[str],
    platform: str | None,
) -> float:
    score = 0.25

    if item.category == category:
        score += 0.14
    else:
        return 0.0

    scope = _load_scope_json(item.applicability_scope)
    if not _function_scope_matches_context(
        scope=scope,
        statement=item.statement,
        function_tags=function_tags,
    ):
        return 0.0
    item_family = _resolve_item_family(subcategory=item.subcategory, scope=scope)
    family_pool = _family_pool(product_family, product_family_secondary)
    if product_family and item_family == product_family:
        score += 0.20
    elif item_family and item_family in family_pool:
        score += 0.10
    elif product_family and item_family and item_family not in family_pool:
        return 0.0
    elif subcategory and item.subcategory and item.subcategory == subcategory:
        score += 0.08
    elif not product_family and (not subcategory or not item.subcategory):
        score += 0.05

    if not _memory_text_matches_product(
        product_title=product_title,
        product_family=product_family,
        core_functions=core_functions,
        visual_features=visual_features,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
        text=" ".join(part for part in [item.statement or "", item.rationale or ""] if part),
    ):
        return 0.0

    item_claim_types = set(json.loads(item.claim_types or "[]"))
    if claim_types:
        overlap = len(item_claim_types.intersection(claim_types))
        score += 0.14 * min(overlap, 2)

    item_asset_types = set(json.loads(item.asset_types or "[]"))
    if asset_types:
        overlap = len(item_asset_types.intersection(asset_types))
        score += 0.10 * min(overlap, 2)

    if platform and item.platform and item.platform == platform:
        score += 0.10

    scope_function_tags = _scope_tag_set(scope, "function_tags")
    scope_use_case_tags = _scope_tag_set(scope, "use_case_tags")
    if function_tags:
        score += 0.10 * min(len(scope_function_tags.intersection(function_tags)), 2)
    if use_case_tags:
        score += 0.08 * min(len(scope_use_case_tags.intersection(use_case_tags)), 2)

    evidence_bonus = min(len(json.loads(item.evidence_refs or "[]")) * 0.02, 0.08)
    recency_bonus = _recency_bonus(item.created_at)
    confidence_bonus = {"high": 0.10, "medium": 0.06, "low": 0.02}.get(item.confidence, 0.02)
    score += confidence_bonus + evidence_bonus + recency_bonus
    return score


def _pattern_score(
    *,
    item: CountryPatternMemory,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    product_family_secondary: list[str],
    claim_types: list[str],
    asset_types: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    product_title: str,
    core_functions: list[str],
    visual_features: list[str],
    platform: str | None,
) -> float:
    score = 0.40

    scope = _scope_key_metadata(item.scope_key or "")
    if not _function_scope_matches_context(
        scope=scope,
        statement=item.statement,
        function_tags=function_tags,
    ):
        return 0.0

    if item.category == category:
        score += 0.18
    elif item.category is None:
        score += 0.08

    family_pool = _family_pool(product_family, product_family_secondary)
    item_family = item.subcategory or _extract_scope_part(item.scope_key or "", 3)
    if product_family and item_family == product_family:
        score += 0.15
    elif item_family and item_family in family_pool:
        score += 0.08
    elif product_family and item_family and item_family not in family_pool:
        return 0.0
    elif subcategory and item.subcategory and item.subcategory == subcategory:
        score += 0.05

    if not _memory_text_matches_product(
        product_title=product_title,
        product_family=product_family,
        core_functions=core_functions,
        visual_features=visual_features,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
        text=item.statement,
    ):
        return 0.0

    scope_key = item.scope_key or ""
    if platform and platform in scope_key:
        score += 0.10
    if any(claim in scope_key for claim in claim_types[:2]):
        score += 0.12
    if any(asset in scope_key for asset in asset_types[:2]):
        score += 0.08
    pattern_function_tags = set(_extract_scope_part(scope_key, 6).split(",")) if _extract_scope_part(scope_key, 6) != "none" else set()
    pattern_use_case_tags = set(_extract_scope_part(scope_key, 7).split(",")) if _extract_scope_part(scope_key, 7) != "none" else set()
    if function_tags:
        score += 0.08 * min(len(pattern_function_tags.intersection(function_tags)), 2)
    if use_case_tags:
        score += 0.06 * min(len(pattern_use_case_tags.intersection(use_case_tags)), 2)

    confidence_bonus = {"high": 0.10, "medium": 0.06, "low": 0.02}.get(item.confidence, 0.02)
    support_bonus = min((item.support_count or 0) * 0.03, 0.15)
    freshness_bonus = min(max(item.freshness_score or 0.0, 0.0), 1.0) * 0.12
    contradiction_penalty = min((item.contradiction_count or 0) * 0.08, 0.24)
    score += confidence_bonus + support_bonus + freshness_bonus - contradiction_penalty
    return score


def _memory_aware_rerank(entries: list[RankedPatternCard | RankedEpisodeCard], *, top_k: int) -> list[RankedPatternCard | RankedEpisodeCard]:
    pool = sorted(entries, key=lambda entry: entry.score, reverse=True)
    selected: list[RankedPatternCard | RankedEpisodeCard] = []
    used_scope_keys: set[str] = set()
    used_intent_keys: set[str] = set()

    while pool and len(selected) < top_k:
        best_idx: int | None = None
        best_score = float("-inf")
        for idx, entry in enumerate(pool):
            adjusted = entry.score
            if entry.scope_key in used_scope_keys:
                adjusted -= 0.12
            if entry.intent_key in used_intent_keys:
                adjusted -= 0.08
            if adjusted > best_score:
                best_score = adjusted
                best_idx = idx
        if best_idx is None:
            break
        winner = pool.pop(best_idx)
        selected.append(winner)
        used_scope_keys.add(winner.scope_key)
        used_intent_keys.add(winner.intent_key)
    return selected


def _procedural_scope_score(
    *,
    item: CountryProceduralMemory,
    category: str,
    subcategory: str | None,
) -> float:
    score = 0.0
    if item.category == category:
        score += 1.0
    elif item.category is None:
        score += 0.2
    else:
        return 0.0

    if subcategory and item.subcategory == subcategory:
        score += 1.0
    elif item.subcategory is None:
        score += 0.3
    elif subcategory is None:
        score += 0.1
    else:
        return 0.0
    return score


def _procedural_scope_label(*, item: CountryProceduralMemory) -> str:
    if item.category and item.subcategory:
        return f"{item.category} / {item.subcategory}"
    if item.category:
        return item.category
    return "cross-category"


def _build_episode_card(*, item: CountryEpisodeMemory, score: float) -> str:
    claim_types = json.loads(item.claim_types or "[]")
    asset_types = json.loads(item.asset_types or "[]")
    evidence_refs = json.loads(item.evidence_refs or "[]")
    scope_label = _memory_scope_label(
        category=item.category,
        subcategory=item.subcategory,
        platform=item.platform,
    )
    scope = _load_scope_json(item.applicability_scope)
    family = _resolve_item_family(subcategory=item.subcategory, scope=scope) or "all"
    function_tags = sorted(_scope_tag_set(scope, "function_tags"))
    use_case_tags = sorted(_scope_tag_set(scope, "use_case_tags"))
    tags = [
        item.memory_type,
        f"family={family}",
        f"scope={scope_label}",
        f"confidence={item.confidence}",
        f"score={score:.2f}",
    ]
    if claim_types:
        tags.append(f"claims={','.join(claim_types[:2])}")
    if asset_types:
        tags.append(f"assets={','.join(asset_types[:2])}")
    if evidence_refs:
        tags.append(f"evidence={min(len(evidence_refs), 9)}")
    if function_tags:
        tags.append(f"fn={','.join(function_tags[:2])}")
    if use_case_tags:
        tags.append(f"use={','.join(use_case_tags[:2])}")
    return f"- [{'|'.join(tags)}] {item.statement}"


def _build_pattern_card(*, item: CountryPatternMemory, score: float) -> str:
    family = item.subcategory or _extract_scope_part(item.scope_key or "", 3) or "all"
    function_part = _extract_scope_part(item.scope_key or "", 6)
    use_case_part = _extract_scope_part(item.scope_key or "", 7)
    scope_label = _memory_scope_label(
        category=item.category,
        subcategory=item.subcategory,
        platform=_extract_platform_from_scope_key(item.scope_key or ""),
    )
    tags = [
        item.pattern_type,
        f"family={family}",
        f"scope={scope_label}",
        f"support={item.support_count}",
        f"conflict={item.contradiction_count}",
        f"freshness={item.freshness_score:.2f}",
        f"confidence={item.confidence}",
        f"score={score:.2f}",
    ]
    if function_part != "none":
        tags.append(f"fn={function_part}")
    if use_case_part != "none":
        tags.append(f"use={use_case_part}")
    return f"- [{'|'.join(tags)}] {item.statement}"


def _episode_scope_key(*, item: CountryEpisodeMemory) -> str:
    scope = _load_scope_json(item.applicability_scope)
    family = _resolve_item_family(subcategory=item.subcategory, scope=scope) or "all"
    return f"{item.market}|{item.category}|{family}|{item.platform or 'all'}"


def _pattern_scope_key(*, item: CountryPatternMemory) -> str:
    family = item.subcategory or _extract_scope_part(item.scope_key or "", 3) or "all"
    return f"{item.market}|{item.category or 'all'}|{family}|{_extract_platform_from_scope_key(item.scope_key or '')}"


def _episode_intent_key(*, item: CountryEpisodeMemory) -> str:
    claim_types = json.loads(item.claim_types or "[]")
    asset_types = json.loads(item.asset_types or "[]")
    if claim_types:
        return f"claim:{claim_types[0]}"
    if asset_types:
        return f"asset:{asset_types[0]}"
    return item.memory_type


def _pattern_intent_key(*, item: CountryPatternMemory) -> str:
    parts = (item.scope_key or "").split("|")
    if len(parts) >= 8 and parts[4] != "none":
        return f"claim:{parts[4].split(',')[0]}"
    if len(parts) >= 8 and parts[5] != "none":
        return f"asset:{parts[5].split(',')[0]}"
    return item.pattern_type


def _extract_platform_from_scope_key(scope_key: str) -> str | None:
    parts = scope_key.split("|")
    if len(parts) >= 2 and parts[1] and parts[1] != "none":
        return parts[1]
    return None


def _extract_scope_part(scope_key: str, index: int) -> str:
    parts = scope_key.split("|")
    if len(parts) > index:
        return parts[index]
    return "none"


def _memory_scope_label(*, category: str | None, subcategory: str | None, platform: str | None) -> str:
    category_part = category or "cross-category"
    subcategory_part = subcategory or "all"
    if platform:
        return f"{category_part}/{subcategory_part}@{platform}"
    return f"{category_part}/{subcategory_part}"


def _recency_bonus(created_at: datetime | None) -> float:
    if created_at is None:
        return 0.0
    age_days = max((datetime.utcnow() - created_at).days, 0)
    if age_days <= 7:
        return 0.08
    if age_days <= 30:
        return 0.05
    if age_days <= 90:
        return 0.02
    return 0.0


async def _get_chroma_section(
    *,
    market: str,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    claim_types: list[str],
    asset_types: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    platform: str | None,
    chroma_client: chromadb.PersistentClient,
) -> str:
    try:
        query_parts = [market, category]
        if product_family:
            query_parts.append(product_family)
        elif subcategory:
            query_parts.append(subcategory)
        query_parts.extend(claim_types[:2])
        query_parts.extend(asset_types[:2])
        query_parts.extend(function_tags[:2])
        query_parts.extend(use_case_tags[:2])
        if platform:
            query_parts.append(platform)
        query = " ".join(part for part in query_parts if part)
        chunks = await semantic_search(chroma_client, query, market.lower(), top_k=3)
        if not chunks:
            return ""
        chunks = [chunk for chunk in chunks if _text_function_compatible(text=chunk, function_tags=function_tags)]
        if not chunks:
            return ""

        lines = ["## 知识库参考"]
        total_chars = len(lines[0])
        for chunk in chunks:
            if total_chars + len(chunk) > MAX_CHROMA_CHARS:
                remaining = MAX_CHROMA_CHARS - total_chars
                if remaining > 100:
                    lines.append(chunk[:remaining] + "…")
                break
            lines.append(chunk)
            total_chars += len(chunk)
        return "\n\n".join(lines)
    except Exception as exc:
        logger.warning("ChromaDB search failed for market=%s: %s", market, exc)
        return ""


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


def _load_scope_json(raw_scope: str | None) -> dict:
    if not raw_scope:
        return {}
    try:
        value = json.loads(raw_scope)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _resolve_item_family(*, subcategory: str | None, scope: dict) -> str | None:
    family = scope.get("product_family")
    if isinstance(family, str) and family:
        return family
    if subcategory:
        return subcategory
    return None


def _scope_tag_set(scope: dict, key: str) -> set[str]:
    value = scope.get(key)
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return set()


def _family_pool(primary: str | None, secondary: list[str]) -> set[str]:
    values = {item for item in secondary if item}
    if primary:
        values.add(primary)
    return values


def _summary_pattern_matches_context(
    text: str,
    *,
    product_title: str,
    product_family: str | None,
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
) -> bool:
    return _memory_text_matches_product(
        product_title=product_title,
        product_family=product_family,
        core_functions=core_functions,
        visual_features=visual_features,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
        text=text,
    )


def _memory_text_matches_product(
    *,
    product_title: str,
    product_family: str | None,
    core_functions: list[str],
    visual_features: list[str],
    function_tags: list[str],
    use_case_tags: list[str],
    text: str,
) -> bool:
    product_sig = build_product_signature(
        title=product_title or product_family or "",
        description=" ".join([*core_functions[:4], *visual_features[:4], *function_tags[:2], *use_case_tags[:2]]),
        family_hint=product_family,
    )
    candidate_sig = infer_signature_from_text(text=text)
    if signatures_conflict(product_sig, candidate_sig):
        return False
    if candidate_sig.gender and not product_sig.gender:
        return False
    if not _text_function_compatible(text=text, function_tags=function_tags):
        return False

    return True


def _text_function_compatible(*, text: str, function_tags: list[str]) -> bool:
    candidate_tags = infer_function_tags_from_text(text)
    if not candidate_tags:
        return True
    current_tags = {str(item) for item in function_tags if str(item)}
    if not current_tags:
        return False
    return not candidate_tags.isdisjoint(current_tags)


def _function_scope_matches_context(*, scope: dict, statement: str, function_tags: list[str]) -> bool:
    current_tags = {str(item) for item in function_tags if str(item)}
    scope_tags = _scope_tag_set(scope, "function_tags")
    required_tags = _scope_tag_set(scope, "required_function_tags")
    inferred_tags = infer_function_tags_from_text(statement)
    bias_flags = _scope_tag_set(scope, "bias_flags")
    conditional_only = bool(scope.get("conditional_only"))

    if "uv_overreach_without_function_tag" in bias_flags and "uv_protection" not in current_tags:
        return False
    if required_tags and not required_tags.issubset(current_tags):
        return False
    if conditional_only:
        candidate_tags = required_tags or scope_tags or inferred_tags
        if candidate_tags and (not current_tags or candidate_tags.isdisjoint(current_tags)):
            return False
    if scope_tags and current_tags and scope_tags.isdisjoint(current_tags) and (conditional_only or required_tags):
        return False
    if not current_tags and (scope_tags or inferred_tags) and (conditional_only or required_tags or bias_flags):
        return False
    return True


def _procedural_matches_context(
    *,
    item: CountryProceduralMemory,
    product_title: str,
    product_family: str | None,
    function_tags: list[str],
    use_case_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
) -> bool:
    text = " ".join(
        [
            json.dumps(json.loads(item.preferred_reasoning_order or "[]"), ensure_ascii=False),
            json.dumps(json.loads(item.checklist_json or "[]"), ensure_ascii=False),
            json.dumps(json.loads(item.high_risk_triggers or "[]"), ensure_ascii=False),
        ]
    )
    return _summary_pattern_matches_context(
        text,
        product_title=product_title,
        product_family=product_family,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
        core_functions=core_functions,
        visual_features=visual_features,
    )


def _scope_key_metadata(scope_key: str) -> dict:
    function_part = _extract_scope_part(scope_key, 6)
    use_case_part = _extract_scope_part(scope_key, 7)
    scope: dict[str, object] = {}
    if function_part != "none":
        scope["function_tags"] = [item for item in function_part.split(",") if item]
    if use_case_part != "none":
        scope["use_case_tags"] = [item for item in use_case_part.split(",") if item]
    return scope


def _pick_scoped_summary(
    scoped_summaries: dict,
    *,
    category: str,
    subcategory: str | None,
    product_family: str | None,
) -> dict | None:
    if not scoped_summaries or not category:
        return None
    candidate_keys: list[str] = []
    if product_family:
        candidate_keys.append(f"{category}::{product_family}")
    if subcategory and subcategory != product_family:
        candidate_keys.append(f"{category}::{subcategory}")
    candidate_keys.append(category)
    for key in candidate_keys:
        item = scoped_summaries.get(key)
        if isinstance(item, dict):
            return item
    return None
