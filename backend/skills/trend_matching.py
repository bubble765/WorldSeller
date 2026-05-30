"""
TrendMatchingSkill: matches product profile against market trend data.
Returns list[TrendMatch] with rubric-based ratings (no numeric formula).
"""
from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, Field

from backend.schemas.country import TrendMatch
from backend.schemas.product import ProductProfile
from backend.utils.llm_client import get_instructor_client, call_with_retry
from backend.utils.product_facets import (
    build_product_signature,
    infer_function_tags_from_text,
    infer_signature_from_text,
    signatures_conflict,
)

logger = logging.getLogger(__name__)


class TrendMatchingOutput(BaseModel):
    matches: list[TrendMatch] = Field(description="Trend matches for this product in this market")


async def run(
    profile: ProductProfile,
    market: str,
    trends: list[dict[str, Any]],
    live_research_text: str = "",
) -> list[TrendMatch]:
    """
    Match product profile against market trend data.
    Returns list[TrendMatch] sorted by overall_rating desc.
    """
    if not trends:
        logger.warning("[%s] No trend data provided.", market)
        return []

    filtered_trends = _prefilter_trends(profile, trends)
    trend_text = json.dumps(filtered_trends, ensure_ascii=False, indent=2)

    client, cfg = get_instructor_client("country_expert")
    live_section = f"\n\n实时搜索补充：\n{live_research_text}" if live_research_text else ""

    prompt = f"""你是 {market} 跨境电商市场的趋势分析师。所有输出字段必须用中文。

商品档案：
- 核心功能：{', '.join(profile.core_functions)}
- 视觉特征：{', '.join(profile.visual_features)}
- 核心卖点：{', '.join(profile.selling_points_raw[:5])}
- 材质：{profile.materials if hasattr(profile, 'materials') else '未提供'}

{market} 市场趋势数据：
{trend_text}
{live_section}

对每个趋势关键词进行评估（所有文本字段用中文）：
1. relevance_level：与商品的相关度（low/medium/high）
2. relevance_reason：相关或不相关的原因（1句中文）
3. growth_signal：该趋势是否在增长（根据数据判断）
4. purchase_intent_signal：该趋势是否有购买意图信号（根据 purchase_intent_signals 字段）
5. cultural_fit_level：与 {market} 文化的契合度（low/medium/high）
6. content_creation_feasibility：能否围绕此趋势创作内容（low/medium/high）
7. risk_flags：使用此趋势的风险（列表，中文）
8. overall_rating：综合匹配质量（low/medium/high），评分标准：
   - high：相关度高 + 增长中 + 文化契合 + 内容可行
   - medium：部分相关 或 有文化契合顾虑
   - low：相关度低 或 风险标记多

额外过滤要求：
- 若趋势词与当前商品的性别、版型、主品类明显不匹配，必须判为 low 并排除。
- 当前商品如果是男士短袖/紧身上衣，不得返回 women/cardigan/jacket/beach cover up 等跨性别或跨品类趋势。

只返回 relevance_level 为 medium 或 high 的趋势，最多返回 8 条。"""

    output = await call_with_retry(
        client,
        TrendMatchingOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )

    # Sort: high > medium > low
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(output.matches, key=lambda m: order.get(m.overall_rating, 2))


def _prefilter_trends(profile: ProductProfile, trends: list[dict[str, Any]]) -> list[dict[str, Any]]:
    profile_sig = build_product_signature(
        title=profile.title,
        description=" ".join(profile.core_functions + profile.visual_features + profile.selling_points_raw[:4]),
        family_hint=getattr(profile, "product_family", None),
    )

    filtered: list[dict[str, Any]] = []
    for item in trends:
        keyword = str(item.get("keyword", ""))
        keyword_local = str(item.get("keyword_local", ""))
        trend_text = " ".join(
            [
                keyword,
                keyword_local,
                str(item.get("keyword_en", "")),
                str(item.get("keyword_ar", "")),
                str(item.get("notes", "")),
            ]
        )
        if not _trend_function_compatible(
            text=trend_text,
            function_tags=list(getattr(profile, "function_tags", []) or []),
        ):
            continue
        trend_sig = infer_signature_from_text(text=f"{keyword} {keyword_local}")
        if signatures_conflict(profile_sig, trend_sig):
            continue

        filtered.append(item)
    return filtered


def _trend_function_compatible(*, text: str, function_tags: list[str]) -> bool:
    candidate_tags = infer_function_tags_from_text(text)
    if not candidate_tags:
        return True
    current_tags = {str(item) for item in function_tags if str(item)}
    if not current_tags:
        return False
    return not candidate_tags.isdisjoint(current_tags)
