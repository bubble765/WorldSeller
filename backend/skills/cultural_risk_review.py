"""
CulturalRiskReviewSkill: identify cultural and compliance risks for a market.
"""
from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel, Field

from backend.schemas.product import ProductProfile
from backend.schemas.country import CountryProfile, CountryTaskPackage
from backend.schemas.risk import CulturalRisk
from backend.utils.llm_client import get_instructor_client, call_with_retry

logger = logging.getLogger(__name__)


class RiskReviewOutput(BaseModel):
    risks: list[CulturalRisk] = Field(description="List of cultural/compliance risks identified")


async def run(
    profile: ProductProfile,
    country_profile: CountryProfile,
    task: CountryTaskPackage,
    memory_context: str = "",
    live_policy_text: str = "",
) -> list[CulturalRisk]:
    """
    Identify cultural risks for launching this product in the given market.
    Returns a list of CulturalRisk objects.
    """
    client, cfg = get_instructor_client("country_expert")

    if country_profile.risk_rules:
        risk_rules_text = "\n".join(
            r if isinstance(r, str) else str(r) for r in country_profile.risk_rules
        )
    else:
        risk_rules_text = "No specific rules listed."

    memory_section = f"\n\n{memory_context}" if memory_context else ""
    live_policy_section = f"\n\n实时政策补充：\n{live_policy_text}" if live_policy_text else ""
    platform = country_profile.platform_primary

    prompt = f"""你是 {country_profile.market} 市场的文化合规专家。所有输出字段必须用中文。

商品：{profile.title}
材质：{', '.join(profile.materials) if hasattr(profile, 'materials') else '未提供'}
认证：{', '.join(profile.certifications) if hasattr(profile, 'certifications') else '未提供'}
视觉特征：{profile.visual_features if hasattr(profile, 'visual_features') else '未提供'}
风险敏感声明：{profile.risk_sensitive_declarations if hasattr(profile, 'risk_sensitive_declarations') else '未提供'}

{country_profile.market} 市场风险规则：
{risk_rules_text}

平台：{platform}{memory_section}{live_policy_section}

识别所有文化、法规和平台合规风险。每条风险包含：
- risk_type：风险类型，从以下选择（cultural/platform_compliance/functional_claim/image/sizing）
- severity：严重程度（low/medium/high）
- description：具体风险描述，1-2句中文
- action：具体缓解措施，中文
- evidence：列出 1-3 条支撑依据，中文

请针对 {country_profile.market} 市场的具体情况，不要给出通用建议。"""

    output = await call_with_retry(
        client,
        RiskReviewOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )

    logger.info("[%s] Cultural risk review: %d risks found.", country_profile.market, len(output.risks))
    return output.risks
