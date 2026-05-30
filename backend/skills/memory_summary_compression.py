"""
MemorySummaryCompressionSkill: compress programmatic memory candidates into a concise summary surface.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class MemorySummaryOutput(BaseModel):
    top_patterns: list[str] = Field(description="中文，Top 5 pattern 摘要，每条 1 句")
    risk_summary: str = Field(description="中文，高频风险摘要，2-3 句")
    procedural_hint_text: str = Field(description="中文，专家分析顺序和检查重点摘要，2-3 句")
    category_patterns: dict[str, str] = Field(description="中文字典，如 {'apparel': '日本更重视参数可信度'}")


async def run(
    *,
    market: str,
    pattern_text: str,
    episode_text: str,
    risk_text: str,
    procedural_text: str,
    category_pattern_text: str,
) -> MemorySummaryOutput:
    client, cfg = get_instructor_client("reflection")
    prompt = f"""你正在总结 {market} 市场累计沉淀的长期情报。请仅用中文输出。

programmatic top pattern candidates：
{pattern_text}

recent episodic memories：
{episode_text}

programmatic risk summary candidate：
{risk_text}

programmatic procedural summary candidate：
{procedural_text}

programmatic category pattern candidates：
{category_pattern_text}

输出要求：
1. top_patterns：最重要的 5 条 pattern 摘要，每条 1 句中文
   - 以 programmatic top pattern candidates 为主，不要凭空新增
2. risk_summary：最常见的风险总结，2-3 句中文
   - 以 programmatic risk summary candidate 为主，可压缩改写
3. procedural_hint_text：分析顺序和检查重点摘要，2-3 句中文
   - 以 programmatic procedural summary candidate 为主，可压缩改写
4. category_patterns：按品类总结规律，输出 JSON dict，值必须是中文
   - 以 programmatic category pattern candidates 为主，不要凭空扩展新 category
"""
    output = await call_with_retry(
        client,
        MemorySummaryOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )
    logger.info("[%s] memory summary compression skill completed", market)
    return output
