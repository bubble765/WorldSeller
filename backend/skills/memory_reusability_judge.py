"""
MemoryReusabilityJudgeSkill: decide whether candidates are broadly reusable or only conditionally valid.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from backend.schemas.memory import MemoryCandidate
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class ReusabilityVerdict(BaseModel):
    candidate_id: str
    reusable: bool = True
    persist_recommendation: bool = True
    conditional_only: bool = False
    reason_brief: str = ""


class ReusabilityVerdictList(BaseModel):
    verdicts: list[ReusabilityVerdict] = Field(default_factory=list)


async def run(
    *,
    market: str,
    category: str,
    product_family: str | None,
    function_tags: list[str],
    candidates: list[MemoryCandidate],
) -> ReusabilityVerdictList:
    if not candidates:
        return ReusabilityVerdictList()
    client, cfg = get_instructor_client("reflection")
    prompt = _build_prompt(
        market=market,
        category=category,
        product_family=product_family,
        function_tags=function_tags,
        candidates=candidates,
    )
    output = await call_with_retry(
        client,
        ReusabilityVerdictList,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] reusability judge skill returned %d verdicts", market, len(output.verdicts))
    return output


def _build_prompt(
    *,
    market: str,
    category: str,
    product_family: str | None,
    function_tags: list[str],
    candidates: list[MemoryCandidate],
) -> str:
    candidate_text = "\n".join(
        f"- candidate_id={item.candidate_id}; type={item.candidate_type}; statement={item.statement}; "
        f"scope={item.scope}; evidence_refs={item.evidence_refs}; reusable={item.reusable}; "
        f"persist_recommendation={item.persist_recommendation}; function_tags={item.scope.get('function_tags', []) if item.scope else []}"
        for item in candidates
    )
    return f"""你是国家专家记忆复用裁决器。请仅输出结构化 JSON。

任务：判断每条 candidate 是否适合长期复用，还是只在特定条件下成立。

当前商品上下文：
- market={market}
- category={category}
- product_family={product_family}
- function_tags={function_tags}

候选列表：
{candidate_text}

判断规则：
1. 若经验明显依赖某个未被当前 function_tags 支持的功能前提（如 UV/UPF/防晒、冷感、速干），应倾向 conditional_only=true
2. 若经验只适用于单次商品、单次成稿文案、单次营销措辞，不应推荐持久化
3. 若经验属于稳定的市场规则、合规门槛、常见退货原因、清晰偏好，可 reusable=true
4. reason_brief 用中文，18 字以内

输出字段：
- reusable：是否适合跨相似商品复用
- persist_recommendation：是否推荐进入持久化主路径
- conditional_only：是否仅在附加条件成立时才有效
"""
