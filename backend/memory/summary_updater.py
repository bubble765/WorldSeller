"""
SummaryUpdateNode for the new memory stack.
Builds country_expert_summary from pattern / episodic / procedural memory.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    CountryEpisodeMemory,
    CountryExpertSummary,
    CountryPatternMemory,
    CountryProceduralMemory,
)
from backend.db.session import commit_with_retry
from backend.memory.patterns import compute_pattern_decayed_freshness
from backend.skills.memory_summary_compression import run as run_memory_summary_compression

logger = logging.getLogger(__name__)
MAX_PATTERN_ROWS = 20
MAX_EPISODE_ROWS = 20
MAX_PROCEDURAL_ROWS = 3


class SummaryOutput(BaseModel):
    top_patterns: list[str] = Field(description="中文，Top 5 pattern 摘要，每条 1 句")
    risk_summary: str = Field(description="中文，高频风险摘要，2-3 句")
    procedural_hint_text: str = Field(description="中文，专家分析顺序和检查重点摘要，2-3 句")
    category_patterns: dict[str, str] = Field(description="中文字典，如 {'apparel': '日本更重视参数可信度'}")
    scoped_summaries: dict[str, dict[str, object]] = Field(
        default_factory=dict,
        description="按 category/subcategory 作用域拆分的摘要",
    )


async def update_summary(market: str, session: AsyncSession) -> None:
    try:
        await _refresh_pattern_decay(market, session)

        existing_result = await session.execute(
            select(CountryExpertSummary).where(CountryExpertSummary.market == market)
        )
        existing_row = existing_result.scalar_one_or_none()

        pattern_rows = await session.execute(
            select(CountryPatternMemory).where(
                CountryPatternMemory.market == market,
            ).order_by(
                CountryPatternMemory.freshness_score.desc(),
                CountryPatternMemory.support_count.desc(),
                CountryPatternMemory.contradiction_count.asc(),
                CountryPatternMemory.last_validated_at.desc(),
            ).limit(MAX_PATTERN_ROWS)
        )
        patterns = pattern_rows.scalars().all()

        episode_rows = await session.execute(
            select(CountryEpisodeMemory).where(
                CountryEpisodeMemory.market == market,
            ).order_by(CountryEpisodeMemory.created_at.desc()).limit(MAX_EPISODE_ROWS)
        )
        episodes = episode_rows.scalars().all()

        procedural_rows = await session.execute(
            select(CountryProceduralMemory).where(
                CountryProceduralMemory.market == market,
            ).order_by(CountryProceduralMemory.last_updated.desc()).limit(MAX_PROCEDURAL_ROWS)
        )
        procedurals = procedural_rows.scalars().all()

        if not patterns and not episodes and not procedurals:
            logger.info("[%s] No memories to summarize.", market)
            return

        latest_timestamps = [
            item.last_consolidated_at for item in patterns if item.last_consolidated_at is not None
        ] + [
            item.created_at for item in episodes if item.created_at is not None
        ] + [
            item.last_updated for item in procedurals if item.last_updated is not None
        ]
        latest_memory_at = max(latest_timestamps) if latest_timestamps else None
        if (
            existing_row is not None
            and existing_row.last_updated is not None
            and latest_memory_at is not None
            and latest_memory_at <= existing_row.last_updated
        ):
            logger.info("[%s] Summary already up to date.", market)
            return

        count_result = await session.execute(
            select(func.count(CountryEpisodeMemory.id)).where(
                CountryEpisodeMemory.market == market
            )
        )
        total_count = count_result.scalar_one()

        fallback_output = _build_summary_fallback(
            patterns=patterns,
            episodes=episodes,
            procedurals=procedurals,
        )
        pattern_text = "\n".join(
            f"- {item}" for item in fallback_output.top_patterns
        ) or "none"
        risk_text = fallback_output.risk_summary or "none"
        procedural_text = fallback_output.procedural_hint_text or "none"
        category_pattern_text = json.dumps(
            fallback_output.category_patterns,
            ensure_ascii=False,
            indent=2,
        )
        episode_text = "\n".join(
            f"[{e.memory_type}|{e.confidence}] {e.statement}"
            for e in episodes[:10]
        ) or "none"

        output = fallback_output
        try:
            compressed = await run_memory_summary_compression(
                market=market,
                pattern_text=pattern_text,
                episode_text=episode_text,
                risk_text=risk_text,
                procedural_text=procedural_text,
                category_pattern_text=category_pattern_text,
            )
            output = SummaryOutput(
                top_patterns=compressed.top_patterns,
                risk_summary=compressed.risk_summary,
                procedural_hint_text=compressed.procedural_hint_text,
                category_patterns=compressed.category_patterns,
                scoped_summaries=fallback_output.scoped_summaries,
            )
        except Exception as exc:
            logger.warning("[%s] Summary LLM compression failed, using fallback: %s", market, exc)

        row = existing_row
        if row is None:
            row = CountryExpertSummary(market=market)
            session.add(row)

        row.analysis_count = total_count
        row.top_patterns = json.dumps(output.top_patterns, ensure_ascii=False)
        row.risk_summary = output.risk_summary
        row.procedural_hint_text = output.procedural_hint_text
        row.category_patterns = json.dumps(output.category_patterns, ensure_ascii=False)
        row.scoped_summaries = json.dumps(output.scoped_summaries, ensure_ascii=False)
        row.last_updated = datetime.utcnow()

        # Backfill legacy columns during migration.
        row.top_insights = row.top_patterns
        row.common_risk_summary = row.risk_summary

        await commit_with_retry(session)
        logger.info("[%s] Summary updated. analysis_count=%d", market, total_count)

    except Exception as exc:
        logger.warning("[%s] Summary update failed: %s", market, exc)


async def _refresh_pattern_decay(market: str, session: AsyncSession) -> None:
    rows = await session.execute(
        select(CountryPatternMemory).where(
            CountryPatternMemory.market == market,
        )
    )
    now = datetime.utcnow()
    changed = False
    for row in rows.scalars().all():
        new_score = _compute_decayed_freshness(
            support_count=row.support_count or 0,
            contradiction_count=row.contradiction_count or 0,
            last_validated_at=row.last_validated_at,
            now=now,
        )
        if row.freshness_score != new_score:
            row.freshness_score = new_score
            changed = True

    if changed:
        await commit_with_retry(session)


def _compute_decayed_freshness(
    *,
    support_count: int,
    contradiction_count: int,
    last_validated_at: datetime | None,
    now: datetime,
) -> float:
    return compute_pattern_decayed_freshness(
        support_count=support_count,
        contradiction_count=contradiction_count,
        last_validated_at=last_validated_at,
        now=now,
    )


def _build_summary_fallback(
    *,
    patterns: list[CountryPatternMemory],
    episodes: list[CountryEpisodeMemory],
    procedurals: list[CountryProceduralMemory],
) -> SummaryOutput:
    top_patterns = [
        _clip_sentence(_format_pattern_summary(pattern))
        for pattern in patterns[:5]
    ]

    risk_patterns = [item for item in patterns if item.pattern_type == "risk"]
    if risk_patterns:
        risk_summary = "；".join(
            _clip_sentence(item.statement, max_len=48)
            for item in risk_patterns[:3]
        )
    else:
        recent_risk_episodes = [item for item in episodes if item.memory_type in {"risk_pattern", "claim_rule"}]
        risk_summary = "；".join(
            _clip_sentence(item.statement, max_len=48)
            for item in recent_risk_episodes[:3]
        )

    procedural_parts: list[str] = []
    for item in procedurals[:2]:
        order = json.loads(item.preferred_reasoning_order or "[]")
        checklist = json.loads(item.checklist_json or "[]")
        triggers = json.loads(item.high_risk_triggers or "[]")
        if order:
            procedural_parts.append(f"{_procedural_scope_label(item)}先看{' / '.join(order[:3])}")
        if checklist:
            procedural_parts.append(f"检查{'；'.join(checklist[:2])}")
        if triggers:
            procedural_parts.append(f"警惕{'；'.join(triggers[:2])}")
    procedural_hint_text = "；".join(_clip_sentence(part, max_len=40) for part in procedural_parts[:4])

    category_patterns: dict[str, str] = {}
    for item in patterns:
        if not item.category or item.category in category_patterns:
            continue
        category_patterns[item.category] = _clip_sentence(item.statement, max_len=48)
        if len(category_patterns) >= 5:
            break

    scoped_summaries = _build_scoped_summaries(
        patterns=patterns,
        episodes=episodes,
        procedurals=procedurals,
    )

    return SummaryOutput(
        top_patterns=top_patterns or ["暂无稳定长期模式"],
        risk_summary=risk_summary or "暂无稳定高频风险摘要",
        procedural_hint_text=procedural_hint_text or "暂无稳定分析顺序提示",
        category_patterns=category_patterns,
        scoped_summaries=scoped_summaries,
    )


def _build_scoped_summaries(
    *,
    patterns: list[CountryPatternMemory],
    episodes: list[CountryEpisodeMemory],
    procedurals: list[CountryProceduralMemory],
) -> dict[str, dict[str, object]]:
    scopes: dict[str, dict[str, object]] = {}

    def ensure_scope(category: str | None, subcategory: str | None) -> dict[str, object] | None:
        if not category:
            return None
        key = _scope_storage_key(category, subcategory)
        entry = scopes.get(key)
        if entry is None:
            entry = {
                "category": category,
                "subcategory": subcategory,
                "top_patterns": [],
                "risk_summary": "",
                "procedural_hint_text": "",
            }
            scopes[key] = entry
        return entry

    pattern_groups: dict[str, list[CountryPatternMemory]] = {}
    for item in patterns:
        if not item.category:
            continue
        key = _scope_storage_key(item.category, item.subcategory)
        pattern_groups.setdefault(key, []).append(item)

    episode_groups: dict[str, list[CountryEpisodeMemory]] = {}
    for item in episodes:
        key = _scope_storage_key(item.category, item.subcategory)
        episode_groups.setdefault(key, []).append(item)

    procedural_groups: dict[str, list[CountryProceduralMemory]] = {}
    for item in procedurals:
        if not item.category:
            continue
        key = _scope_storage_key(item.category, item.subcategory)
        procedural_groups.setdefault(key, []).append(item)

    all_scope_keys = set(pattern_groups) | set(episode_groups) | set(procedural_groups)
    for scope_key in sorted(all_scope_keys):
        category, subcategory = _scope_storage_parts(scope_key)
        scope_entry = ensure_scope(category, subcategory)
        if scope_entry is None:
            continue
        scope_patterns = pattern_groups.get(scope_key, [])
        scope_episodes = episode_groups.get(scope_key, [])
        scope_procedurals = procedural_groups.get(scope_key, [])

        top_patterns = [
            _clip_sentence(_format_pattern_summary(pattern))
            for pattern in scope_patterns[:3]
        ]
        risk_patterns = [item for item in scope_patterns if item.pattern_type == "risk"]
        if risk_patterns:
            risk_summary = "；".join(
                _clip_sentence(item.statement, max_len=48)
                for item in risk_patterns[:2]
            )
        else:
            risk_summary = "；".join(
                _clip_sentence(item.statement, max_len=48)
                for item in scope_episodes
                if item.memory_type in {"risk_pattern", "claim_rule"}
            )
        procedural_hint_text = _build_scope_procedural_summary(scope_procedurals[:2])

        scope_entry["top_patterns"] = top_patterns[:3]
        scope_entry["risk_summary"] = risk_summary or ""
        scope_entry["procedural_hint_text"] = procedural_hint_text or ""

    return scopes


def _build_scope_procedural_summary(procedurals: list[CountryProceduralMemory]) -> str:
    parts: list[str] = []
    for item in procedurals:
        order = json.loads(item.preferred_reasoning_order or "[]")
        checklist = json.loads(item.checklist_json or "[]")
        triggers = json.loads(item.high_risk_triggers or "[]")
        if order:
            parts.append(f"{_procedural_scope_label(item)}先看{' / '.join(order[:3])}")
        if checklist:
            parts.append(f"检查{'；'.join(checklist[:2])}")
        if triggers:
            parts.append(f"警惕{'；'.join(triggers[:2])}")
    return "；".join(_clip_sentence(part, max_len=40) for part in parts[:4])


def _format_pattern_summary(item: CountryPatternMemory) -> str:
    scope_text = _scope_text(item.category, item.subcategory)
    return (
        f"{scope_text}：{item.statement}"
        f"（support={item.support_count}，conflict={item.contradiction_count}，freshness={item.freshness_score:.2f}）"
    )


def _scope_text(category: str | None, subcategory: str | None) -> str:
    if category and subcategory:
        return f"{category}/{subcategory}"
    if category:
        return category
    return "cross-category"


def _scope_storage_key(category: str | None, subcategory: str | None) -> str:
    if not category:
        return "cross-category"
    if subcategory:
        return f"{category}::{subcategory}"
    return category


def _scope_storage_parts(scope_key: str) -> tuple[str | None, str | None]:
    if scope_key == "cross-category":
        return None, None
    if "::" in scope_key:
        category, subcategory = scope_key.split("::", 1)
        return category, subcategory
    return scope_key, None


def _procedural_scope_label(item: CountryProceduralMemory) -> str:
    return _scope_text(item.category, item.subcategory)


def _clip_sentence(text: str, *, max_len: int = 72) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= max_len:
        return normalized
    return normalized[: max_len - 1] + "…"
