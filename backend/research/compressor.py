from __future__ import annotations

import json
import logging

from pydantic import BaseModel, Field

from backend.research.schemas import SearchCompressionInput, SearchSummaryOutput
from backend.utils.llm_client import call_with_retry, get_instructor_client

logger = logging.getLogger(__name__)


class _SearchSummaryOutput(SearchSummaryOutput):
    trend_summary_lines: list[str] = Field(default_factory=list, max_length=3)
    policy_summary_lines: list[str] = Field(default_factory=list, max_length=2)
    consumer_phrase_lines: list[str] = Field(default_factory=list, max_length=2)


async def summarize_search_bundle(compression_input: SearchCompressionInput) -> SearchSummaryOutput:
    client, cfg = get_instructor_client("research_summary")

    payload = {
        "market": compression_input.market,
        "language": compression_input.language,
        "product_family": compression_input.product_family,
        "function_tags": compression_input.function_tags,
        "use_case_tags": compression_input.use_case_tags,
        "top_keywords": compression_input.top_keywords[:8],
        "top_certifications": compression_input.top_certifications[:5],
        "top_claims": compression_input.top_claims[:6],
        "trend_highlights": [_item_to_highlight(item) for item in compression_input.trend_results[:2]],
        "policy_highlights": [_item_to_highlight(item) for item in compression_input.policy_results[:2]],
        "consumer_highlights": [_item_to_highlight(item) for item in compression_input.consumer_results[:2]],
    }

    prompt = f"""你是跨境电商国家研究摘要器。请根据结构化搜索结果，输出可供国家 agent 使用的精简研究结论。

要求：
- 只输出结构化 JSON
- trend_summary_lines 最多 3 条
- policy_summary_lines 最多 2 条
- consumer_phrase_lines 最多 2 条
- 每条 1 句中文
- 不要复述网页原文
- 不要输出解释过程
- 结论必须面向当前商品族和当前国家市场

输入：
{json.dumps(payload, ensure_ascii=False, indent=2)}
"""

    return await call_with_retry(
        client,
        _SearchSummaryOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )


def _item_to_highlight(item) -> dict:
    return {
        "title": item.title,
        "snippet": item.snippet,
        "source_type": item.source_type,
        "source_domain": item.source_domain,
        "query": item.query,
    }
