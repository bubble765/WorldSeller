"""
CompetitorReviewMiningSkill: extracts competitive insights from raw review data.
"""
from __future__ import annotations

import logging
from typing import Any

from backend.schemas.product import ProductProfile
from backend.schemas.country import CompetitorInsights
from backend.utils.llm_client import get_instructor_client, call_with_retry
from backend.utils.country_profile_conditioning import build_function_scope_guardrails
from backend.utils.product_facets import (
    build_product_signature,
    infer_function_tags_from_text,
    infer_signature_from_text,
    signatures_conflict,
)

logger = logging.getLogger(__name__)


async def run(
    profile: ProductProfile,
    market: str,
    reviews: list[dict[str, Any]],
) -> CompetitorInsights:
    """Mine competitor reviews for actionable insights."""
    scoped_reviews = _filter_reviews_for_current_product(profile, reviews)
    review_text = "\n".join(
        f"[{r.get('sentiment','?')}|rating={r.get('rating','?')}] "
        f"praise={r.get('praise_points',[])} complaint={r.get('complaint_points',[])} "
        f"motivation={r.get('purchase_motivation','')}"
        for r in scoped_reviews[:20]
    )

    client, cfg = get_instructor_client("country_expert")
    prompt = f"""你正在分析 {market} 市场的竞品评论数据。所有输出字段必须用中文。

商品：{profile.title}
product_family：{getattr(profile, 'product_family', '')}
visual_features：{', '.join(getattr(profile, 'visual_features', [])[:5])}
核心功能：{', '.join(profile.core_functions)}
function_tags：{', '.join(getattr(profile, 'function_tags', []) or []) or '无'}
use_case_tags：{', '.join(getattr(profile, 'use_case_tags', []) or []) or '无'}

已按当前商品相关性过滤后的竞品评论（原始 {len(reviews)} 条，保留 {len(scoped_reviews)} 条，最多展示 20 条）：
{review_text}

提取以下内容（全部用中文）：
1. purchase_motivations：买家购买此类商品的核心动机（前3条）
2. common_complaints：买家的主要不满或未被满足的需求（前3条）
3. decision_barriers：阻碍购买的因素（前3条）
4. differentiation_opportunities：我们的商品相比竞品的差异化机会（2-3条）

强约束：
- 只总结与当前商品族、当前功能范围、当前使用场景真正相关的评论主题。
- 若评论中出现明显属于其他品类、其他功能路线、其他性别定向商品的内容，只能视为噪声，不得上升为当前商品的核心购买动机或差异化方向。
- 当前商品没有明确证据支持的功能前提（例如 UV/UPF/防晒），不得把相关评论主题总结为当前商品的核心动机、主要门槛或优先开发方向。
- 若评论语料同时混有男款、女款或其他细分人群内容，应优先提炼对当前商品更通用、更可复用的洞察，避免把“女性专属版型”“男性专属版型”等专门化经验当作默认结论。

功能范围约束：
{build_function_scope_guardrails(profile)}

请针对 {market} 市场给出具体洞察，不要泛泛而谈。"""

    return await call_with_retry(
        client,
        CompetitorInsights,
        [{"role": "user", "content": prompt}],
        **cfg,
    )


def _filter_reviews_for_current_product(profile: ProductProfile, reviews: list[dict[str, Any]]) -> list[dict[str, Any]]:
    product_sig = build_product_signature(
        title=profile.title,
        description=" ".join(
            [
                *list(getattr(profile, "core_functions", []) or []),
                *list(getattr(profile, "visual_features", []) or []),
                *list(getattr(profile, "selling_points_raw", [])[:5] or []),
            ]
        ),
        family_hint=getattr(profile, "product_family", None),
    )
    current_tags = {str(item) for item in getattr(profile, "function_tags", []) or []}

    kept: list[dict[str, Any]] = []
    fallback: list[dict[str, Any]] = []
    for review in reviews:
        review_text = " ".join(
            [
                *[str(item) for item in review.get("praise_points", []) or []],
                *[str(item) for item in review.get("complaint_points", []) or []],
                str(review.get("purchase_motivation", "") or ""),
            ]
        ).strip()
        if not review_text:
            continue
        fallback.append(review)

        review_sig = infer_signature_from_text(text=review_text)
        if signatures_conflict(product_sig, review_sig):
            continue

        review_tags = infer_function_tags_from_text(review_text)
        if review_tags and current_tags and review_tags.isdisjoint(current_tags):
            continue
        if review_tags and not current_tags:
            continue

        kept.append(review)

    if kept:
        return kept
    return fallback[:12]
