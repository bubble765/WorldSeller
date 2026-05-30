from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


SearchType = Literal["trend", "policy", "consumer_phrase"]
SourceType = Literal["official", "marketplace", "media", "community", "other"]
ConfidenceLevel = Literal["low", "medium", "high"]


class WebSearchItem(BaseModel):
    query: str
    market: str
    language: str = ""
    title: str
    snippet: str
    url: str
    source_domain: str = ""
    source_type: SourceType = "other"
    search_type: SearchType


class SearchCompressionInput(BaseModel):
    market: str
    language: str = ""
    product_family: str = ""
    function_tags: list[str] = Field(default_factory=list)
    use_case_tags: list[str] = Field(default_factory=list)
    trend_results: list[WebSearchItem] = Field(default_factory=list)
    policy_results: list[WebSearchItem] = Field(default_factory=list)
    consumer_results: list[WebSearchItem] = Field(default_factory=list)
    top_keywords: list[str] = Field(default_factory=list)
    top_certifications: list[str] = Field(default_factory=list)
    top_claims: list[str] = Field(default_factory=list)


class SearchSummaryOutput(BaseModel):
    trend_summary_lines: list[str] = Field(default_factory=list)
    policy_summary_lines: list[str] = Field(default_factory=list)
    consumer_phrase_lines: list[str] = Field(default_factory=list)
    search_confidence: ConfidenceLevel = "medium"


class CountryWebResearchBundle(BaseModel):
    market: str
    queries: list[str] = Field(default_factory=list)
    trend_results: list[WebSearchItem] = Field(default_factory=list)
    policy_results: list[WebSearchItem] = Field(default_factory=list)
    consumer_results: list[WebSearchItem] = Field(default_factory=list)
    top_keywords: list[str] = Field(default_factory=list)
    top_certifications: list[str] = Field(default_factory=list)
    top_claims: list[str] = Field(default_factory=list)
    trend_summary_lines: list[str] = Field(default_factory=list)
    policy_summary_lines: list[str] = Field(default_factory=list)
    consumer_phrase_lines: list[str] = Field(default_factory=list)
    search_confidence: ConfidenceLevel = "medium"

    def as_markdown(self) -> str:
        parts: list[str] = []
        if self.trend_summary_lines:
            parts.append("## Live Trend Signals\n" + "\n".join(f"- {item}" for item in self.trend_summary_lines[:3]))
        if self.policy_summary_lines:
            parts.append("## Live Policy Signals\n" + "\n".join(f"- {item}" for item in self.policy_summary_lines[:2]))
        if self.consumer_phrase_lines:
            parts.append("## Live Consumer Phrases\n" + "\n".join(f"- {item}" for item in self.consumer_phrase_lines[:2]))
        if self.top_keywords or self.top_certifications or self.top_claims:
            lines = ["## Live Search Signals"]
            if self.top_keywords:
                lines.append(f"- 高频关键词：{', '.join(self.top_keywords[:6])}")
            if self.top_certifications:
                lines.append(f"- 高频认证词：{', '.join(self.top_certifications[:4])}")
            if self.top_claims:
                lines.append(f"- 高频功能词：{', '.join(self.top_claims[:4])}")
            parts.append("\n".join(lines))
        return "\n\n".join(parts)
