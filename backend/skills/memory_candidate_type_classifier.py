"""
MemoryCandidateTypeClassifierSkill: classify extracted memory candidates into fixed memory types.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from backend.schemas.memory import MemoryCandidateType
from backend.skills.memory_extraction import MemoryCandidateRawDraft
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class CandidateTypeLabel(BaseModel):
    row_index: int = Field(ge=1)
    candidate_type: MemoryCandidateType
    reason_brief: str = ""


class CandidateTypeLabelList(BaseModel):
    labels: list[CandidateTypeLabel] = Field(default_factory=list)


async def run(
    *,
    market: str,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    function_tags: list[str],
    candidates: list[MemoryCandidateRawDraft],
) -> CandidateTypeLabelList:
    if not candidates:
        return CandidateTypeLabelList()
    client, cfg = get_instructor_client("reflection")
    prompt = _build_prompt(
        market=market,
        category=category,
        subcategory=subcategory,
        product_family=product_family,
        function_tags=function_tags,
        candidates=candidates,
    )
    output = await call_with_retry(
        client,
        CandidateTypeLabelList,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] memory candidate type classifier returned %d labels", market, len(output.labels))
    return output


def _build_prompt(
    *,
    market: str,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    function_tags: list[str],
    candidates: list[MemoryCandidateRawDraft],
) -> str:
    candidate_text = "\n".join(
        (
            f"- row_index={idx}; statement={item.statement}; source_blocks={item.source_blocks}; "
            f"claim_types={item.claim_types}; asset_types={item.asset_types}; scope={item.scope}; "
            f"reusable={item.reusable}; supported_by_evidence={item.supported_by_evidence}"
        )
        for idx, item in enumerate(candidates, start=1)
    )
    return f"""你是国家专家记忆候选分类器。请仅输出结构化 JSON。

任务：把每条候选归入以下固定类型之一：
- positioning_rule：稳定定位规则、价值主张表达规律
- audience_preference：目标人群偏好、购买触发点
- risk_pattern：高频风险、误解、退货/踩雷点
- claim_rule：宣称限制、合规表达边界、必须补充的说明
- asset_preference：图片/视频/展示素材偏好
- competition_pattern：竞品格局、同类竞对策略规律
- content_preference：标题、卖点顺序、内容呈现偏好
- procedural_hint：分析步骤、检查顺序、排查提示
- counterexample：反例、在特定条件下不成立的经验

当前上下文：
- market={market}
- category={category}
- subcategory={subcategory}
- product_family={product_family}
- function_tags={function_tags}

候选列表：
{candidate_text}

分类规则：
1. 每条候选必须且只能分到 1 个 candidate_type
2. 若核心内容是“怎么判断/先看什么/检查什么”，优先归为 procedural_hint
3. 若核心内容是“不要怎么说/需要补什么证据/宣称边界”，优先归为 claim_rule
4. 若核心内容是“用户更在意什么/被什么打动”，优先归为 audience_preference
5. 若核心内容是“高频出错点/争议点/误导风险”，优先归为 risk_pattern
6. reason_brief 用中文，12 个字以内
7. row_index 必须与输入一致，不要遗漏，不要新增
"""
