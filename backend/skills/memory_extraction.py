"""
MemoryExtractionSkill: extract bounded reusable memory candidates from one country analysis.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from pydantic import BaseModel, Field

from backend.schemas.memory import (
    MemoryConfidence,
    MemoryExtractionInput,
    MemoryTimeSensitivity,
)
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class MemoryCandidateRawDraft(BaseModel):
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


class MemoryCandidateRawDraftList(BaseModel):
    memory_candidates: list[MemoryCandidateRawDraft] = Field(default_factory=list)


@dataclass
class MemoryExtractionSkillInput:
    memory_input: MemoryExtractionInput
    evidence_text: str
    positioning_text: str
    risk_text: str
    trend_text: str
    competitor_text: str
    content_text: str
    target_count: int
    max_count: int


async def run(skill_input: MemoryExtractionSkillInput) -> MemoryCandidateRawDraftList:
    client, cfg = get_instructor_client("reflection")
    prompt = _build_prompt(skill_input)
    output = await call_with_retry(
        client,
        MemoryCandidateRawDraftList,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] memory extraction skill returned %d drafts", skill_input.memory_input.market, len(output.memory_candidates))
    return output


def _build_prompt(skill_input: MemoryExtractionSkillInput) -> str:
    memory_input = skill_input.memory_input
    return f"""你是跨境电商国家专家记忆抽取器。请仅输出结构化 JSON。

任务：从本次 {memory_input.market} 市场分析中抽取 {skill_input.target_count} 条左右、最多 {skill_input.max_count} 条可复用记忆候选。

候选来源块：
- positioning_source
- risk_source
- trend_source
- competitor_source
- content_strategy_source

内容倾向：
- 优先提炼“规则、偏好、风险、流程提示”
- 每条候选只表达 1 个清晰经验
- 允许不同候选分别来自定位、风险、趋势、竞品、内容策略

禁止抽取：
- localized_market_assets
- 单次商品专属尺寸/颜色/材质细节
- 完整成稿文案
- 未绑定 evidence 的泛化描述

当前上下文：
market={memory_input.market}
platform={memory_input.platform}
category={memory_input.category}
subcategory={memory_input.subcategory}
product_family={memory_input.product_family}
product_family_secondary={memory_input.product_family_secondary}
function_tags={memory_input.function_tags}
use_case_tags={memory_input.use_case_tags}

positioning_source:
{skill_input.positioning_text}

risk_source:
{skill_input.risk_text}

trend_source:
{skill_input.trend_text}

competitor_source:
{skill_input.competitor_text}

content_strategy_source:
{skill_input.content_text}

evidence_source:
{skill_input.evidence_text}

输出要求：
- source_blocks 只能从以下枚举中选择：positioning_source, risk_source, trend_source, competitor_source, content_strategy_source
- evidence_refs 只能引用 evidence_source 中给出的 ev_* id
- reusable / country_specific / supported_by_evidence 必须显式填写
- market/category/platform/subcategory 必须与当前上下文一致，除非字段为空
- statement 使用中文，1-2 句，描述可复用经验，不得复制完整成稿
- scope 用 JSON object，描述适用范围
- 不要输出 candidate_type，这一步只负责抽取候选内容本身
- 不要复述长文案，不要输出解释过程
"""
