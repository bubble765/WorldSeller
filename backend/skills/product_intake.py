"""
ProductIntakeSkill: parse raw ProductInput into a structured ProductProfile.
"""
from __future__ import annotations

import logging
import uuid
from pydantic import BaseModel, Field

from backend.schemas.product import (
    ApparelFunctionTag,
    PreferredApparelProductFamily,
    ApparelUseCaseTag,
    ProductInput,
    ProductProfile,
)
from backend.utils.product_facets import discover_function_tag_candidates, infer_function_tags_from_text
from backend.utils.llm_client import get_instructor_client, call_with_retry

logger = logging.getLogger(__name__)


def _apply_function_tag_fallback(
    *,
    product_input: ProductInput,
    function_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    selling_points_raw: list[str],
) -> list[str]:
    if product_input.function_tags:
        return list(dict.fromkeys(product_input.function_tags))[:4]
    evidence_text = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
            *product_input.materials,
            *product_input.certifications,
            *core_functions[:5],
            *visual_features[:5],
            *selling_points_raw[:6],
        ]
    )
    inferred = infer_function_tags_from_text(evidence_text)
    return list(dict.fromkeys([*function_tags, *sorted(inferred)]))[:4]


class ProductProfileOutput(BaseModel):
    category: str = Field(description="Product category. Current system scope is apparel only")
    subcategory: str = Field(description="Legacy coarse label")
    product_family: PreferredApparelProductFamily = Field(description="Primary apparel family")
    product_family_secondary: list[PreferredApparelProductFamily] = Field(default_factory=list, description="Optional secondary apparel families")
    product_family_confidence: float = Field(ge=0.0, le=1.0)
    function_tags: list[ApparelFunctionTag] = Field(default_factory=list)
    use_case_tags: list[ApparelUseCaseTag] = Field(default_factory=list)
    core_functions: list[str] = Field(description="Core functional benefits, 3-5 items")
    visual_features: list[str] = Field(description="Visual/aesthetic features, 3-5 items")
    selling_points_raw: list[str] = Field(description="Raw selling points before localization, 5-8 items")
    non_editable_facts: list[str] = Field(description="Fixed facts that cannot change (certifications, materials)")
    risk_sensitive_declarations: dict[str, str] = Field(
        description="Claims needing compliance review. Key=claim name, value=reason. E.g. {'UV 98% block': 'requires FTC certification'}"
    )


async def run(product_input: ProductInput) -> ProductProfile:
    """Parse ProductInput → ProductProfile via LLM."""
    client, cfg = get_instructor_client("product_intake")

    prompt = f"""分析以下商品，提取结构化档案信息。所有文本字段必须用中文输出。

商品标题：{product_input.title}
描述：{product_input.description}
材质：{', '.join(product_input.materials)}
认证：{', '.join(product_input.certifications)}
平台：{product_input.platform}
目标市场：{', '.join(product_input.target_markets)}
图片描述：{product_input.image_description or '未提供'}

提取以下内容（全部用中文）：
1. category：当前固定输出 apparel
2. subcategory：兼容旧字段，保持粗粒度
3. product_family：从 outerwear / top / pants / shorts / underwear / footwear / socks / headwear / scarf / gloves 中选一个
4. product_family_secondary：可选次级族标签，最多2个
5. product_family_confidence：0-1 小数
6. function_tags：从 uv_protection / cool_touch / quick_dry / packable / wash_durability / water_repellent / windproof / waterproof / breathable / abrasion_resistant / stretch / size_sensitive / heat_shield 中选 0-4 个
7. use_case_tags：从 commute / office_casual / sports / travel / driving / outdoor_walk / cycling / outdoor_work / dailywear 中选 2-4 个
8. core_functions：商品解决了哪些功能性问题？（3-5条具体功能）
9. visual_features：外观/手感如何？（3-5条视觉/触感描述）
10. selling_points_raw：本地化前的核心卖点（5-8条）
11. non_editable_facts：不可修改的固定事实（认证、精确材质、已验证规格）
12. risk_sensitive_declarations：需要合规审查的声明，格式为 {{声明: 原因}}

补充规则：
- 所有功能标签都必须有标题、描述或图片中的明确依据，不要因为品类本身就默认加任何标签。
- 不要默认选择 uv_protection、cool_touch、quick_dry 等标签；只有内容明确支持时才选。
- 对冲锋衣、windbreaker、shell jacket 一类商品，只有在文本或图片明确支持时，才可选择 windproof / waterproof / breathable / abrasion_resistant。
- 短袖、长袖、背心等都归入 top，袖长不单独作为主族。
- 牛仔裤、长裤、西裤、休闲裤都归入 pants；只有明确是短裤时才归入 shorts。
- 鞋子归入 footwear；袜子归入 socks；手套归入 gloves；围巾归入 scarf；内裤/文胸/平角裤等归入 underwear。
- 旧标签如 arm_sleeve / accessory_textile 不要在新输出中使用。

请针对该商品给出具体内容，不要泛泛而谈。"""

    output = await call_with_retry(
        client,
        ProductProfileOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )

    function_tags = _apply_function_tag_fallback(
        product_input=product_input,
        function_tags=list(output.function_tags),
        core_functions=output.core_functions,
        visual_features=output.visual_features,
        selling_points_raw=output.selling_points_raw,
    )

    return ProductProfile(
        product_id=str(uuid.uuid4()),
        title=product_input.title,
        category=output.category,
        subcategory=output.subcategory,
        product_family=product_input.product_family or output.product_family,
        product_family_secondary=product_input.product_family_secondary or output.product_family_secondary,
        product_family_confidence=1.0 if product_input.product_family else output.product_family_confidence,
        function_tags=function_tags,
        function_tag_candidates=discover_function_tag_candidates(
            field_texts={
                "core_functions": output.core_functions,
                "visual_features": output.visual_features,
                "selling_points_raw": output.selling_points_raw,
                "title": [product_input.title],
                "description": [product_input.description],
            },
            existing_tags=function_tags,
        ),
        use_case_tags=product_input.use_case_tags or output.use_case_tags,
        core_functions=output.core_functions,
        visual_features=output.visual_features,
        selling_points_raw=output.selling_points_raw,
        non_editable_facts=output.non_editable_facts,
        risk_sensitive_declarations=output.risk_sensitive_declarations,
        materials=product_input.materials,
        certifications=product_input.certifications,
        target_markets=product_input.target_markets,
    )
