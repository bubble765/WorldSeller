"""
LocalizedContentSkill: generates listing title, bullets, ad keywords,
and short video script for a specific market.
"""
from __future__ import annotations

import logging
from pydantic import BaseModel, Field

from backend.schemas.product import ProductProfile
from backend.schemas.country import CountryProfile, TrendMatch
from backend.utils.country_profile_conditioning import build_function_scope_guardrails
from backend.utils.gender_evidence import GenderEvidenceSummary
from backend.utils.llm_client import get_instructor_client, call_with_retry

logger = logging.getLogger(__name__)


class VideoScript(BaseModel):
    hook: str = Field(description="Opening hook line, ≤15 words")
    scene_1: str = Field(description="First scene description")
    scene_2: str = Field(description="Second scene description")
    scene_3: str = Field(description="Third scene description")
    voiceover: str = Field(description="Full voiceover text")
    caption: str = Field(description="On-screen caption / overlay text")
    cta: str = Field(description="Call-to-action line")
    visual_notes: str = Field(description="Key visual/styling notes for production")
    risk_notes: str = Field(description="Cultural/compliance notes to flag")


class LocalizedContentOutput(BaseModel):
    listing_title: str = Field(description="中文策略标题，不得使用目标市场语言")
    listing_bullets: list[str] = Field(description="中文策略卖点，5条，不得使用目标市场语言")
    ad_keywords: list[str] = Field(description="中文关键词策略，10-15个，不得使用目标市场语言")
    short_video_script: VideoScript = Field(description="中文策略脚本")
    primary_positioning: str = Field(description="中文的一句话定位")
    top_selling_points: list[str] = Field(description="中文核心卖点，3-5条")
    listing_title_local: str = Field(description="目标市场语言的最终投放标题")
    listing_bullets_local: list[str] = Field(description="目标市场语言的 5 条投放卖点")
    ad_keywords_local: list[str] = Field(description="目标市场语言的 10-15 个广告关键词")
    short_video_script_local: VideoScript = Field(description="目标市场语言的视频投放脚本")


async def run(
    profile: ProductProfile,
    country_profile: CountryProfile,
    trends: list[TrendMatch],
    competitor_insights: dict,
    memory_context: str,
    gender_evidence: GenderEvidenceSummary,
) -> LocalizedContentOutput:
    """
    Generate localized listing content and short video script for a market.
    """
    client, cfg = get_instructor_client("country_expert")

    trend_summary = "\n".join(
        f"- {t.keyword} ({t.relevance_level}): {t.relevance_reason}"
        for t in trends[:5]
    )

    competitor_summary = ""
    if competitor_insights:
        motivations = competitor_insights.get("purchase_motivations", [])
        complaints = competitor_insights.get("common_complaints", [])
        opportunities = competitor_insights.get("differentiation_opportunities", [])
        competitor_summary = (
            f"Buyer motivations: {', '.join(motivations[:3])}\n"
            f"Competitor weaknesses: {', '.join(complaints[:3])}\n"
            f"Differentiation opportunities: {', '.join(opportunities[:3])}"
        )

    prompt = f"""你是 {country_profile.market} 市场的跨境电商本地化专家。

商品信息：
- 标题：{profile.title}
- product_family：{getattr(profile, 'product_family', '')}
- function_tags：{', '.join(getattr(profile, 'function_tags', []) or []) or '无'}
- use_case_tags：{', '.join(getattr(profile, 'use_case_tags', []) or []) or '无'}
- 核心功能：{', '.join(profile.core_functions)}
- 核心卖点：{', '.join(profile.selling_points_raw[:5])}
- 视觉特征：{', '.join(profile.visual_features[:3])}
- 不可修改事实：{', '.join(profile.non_editable_facts)}
- 风险敏感声明：{profile.risk_sensitive_declarations}

{country_profile.market} 市场档案：
- 消费者偏好：{', '.join(country_profile.consumer_preferences[:5])}
- 内容风格：{', '.join(country_profile.content_style[:3])}
- 平台规则：{', '.join(country_profile.platform_notes[:3])}
- 本地关键词：{', '.join(country_profile.local_keywords[:8])}

趋势匹配：
{trend_summary}

竞品洞察：
{competitor_summary}

记忆上下文（积累的市场情报）：
{memory_context}

性别证据判断：
{gender_evidence.as_markdown()}

请输出两套内容：

A. 中文策略稿（仅供中国卖家内部审阅）
1. listing_title：中文策略标题
2. listing_bullets：中文策略卖点 5 条
3. ad_keywords：中文策略关键词 10-15 个
4. short_video_script：中文策略脚本
5. primary_positioning：中文定位
6. top_selling_points：中文核心卖点

B. 目标市场最终投放文案（仅以下字段允许使用目标市场语言）
7. listing_title_local：{country_profile.language} 的最终投放标题
8. listing_bullets_local：{country_profile.language} 的 5 条投放卖点
9. ad_keywords_local：{country_profile.language} 的 10-15 个广告关键词
10. short_video_script_local：{country_profile.language} 的视频投放脚本

强约束：
- A 部分所有字段必须使用中文。
- A 部分禁止使用目标市场语言、禁止夹杂目标市场原文。
- B 部分必须使用目标市场语言。
- B 部分只能使用一种目标语言，禁止双语混写，禁止夹杂英文或其他语言。
- 严格遵守平台规则和文化偏好。"""

    prompt += f"""

功能范围约束：
{build_function_scope_guardrails(profile)}

性别定位约束：
- 若 allow_gendered_positioning=no，则中文和目标语文案都必须保持中性，不得擅自写成女士/男士/women/men/Damen/Herren/femme/homme/نسائي/رجالي 等性别定位词。
- 若 allow_gendered_positioning=yes，可在证据支持的前提下使用明确性别定位，但不得夸大为与当前商品无关的专属版型或审美路线。
"""

    output = await call_with_retry(
        client,
        LocalizedContentOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    return output
