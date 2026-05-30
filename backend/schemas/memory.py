from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .country import CompetitorInsights, TrendMatch, ShortVideoScript
from .evidence import Evidence
from .product import ApparelFunctionTag, ApparelProductFamily, ApparelUseCaseTag, ProductProfile
from .risk import CulturalRisk


MemoryCandidateType = Literal[
    "positioning_rule",
    "risk_pattern",
    "claim_rule",
    "audience_preference",
    "asset_preference",
    "competition_pattern",
    "content_preference",
    "procedural_hint",
    "counterexample",
]

MemoryTimeSensitivity = Literal["stable", "seasonal", "trend_sensitive"]
MemoryConfidence = Literal["low", "medium", "high"]

MemoryDecisionType = Literal[
    "persist_as_episode",
    "discard",
    "merge_with_existing",
    "mark_conflict",
    "promote_to_pattern_candidate",
    "trace_only",
]

PatternType = Literal["positioning", "risk", "content", "procedural"]


class PositioningSource(BaseModel):
    primary_positioning: str = ""
    target_customer: str = ""
    top_selling_points: list[str] = Field(default_factory=list)


class RiskSource(BaseModel):
    cultural_risks: list[CulturalRisk] = Field(default_factory=list)
    required_asset_changes: list[str] = Field(default_factory=list)
    product_adjustment_suggestions: list[str] = Field(default_factory=list)


class TrendSource(BaseModel):
    trend_matches: list[TrendMatch] = Field(default_factory=list)


class CompetitorSource(BaseModel):
    competitor_insights: CompetitorInsights | None = None


class ContentStrategySource(BaseModel):
    listing_title: str = ""
    listing_bullets: list[str] = Field(default_factory=list)
    ad_keywords: list[str] = Field(default_factory=list)
    short_video_script: ShortVideoScript | None = None


class MemoryExtractionInput(BaseModel):
    market: str
    platform: str | None = None
    category: str
    subcategory: str | None = None
    product_family: ApparelProductFamily | None = None
    product_family_secondary: list[ApparelProductFamily] = Field(default_factory=list)
    function_tags: list[ApparelFunctionTag] = Field(default_factory=list)
    use_case_tags: list[ApparelUseCaseTag] = Field(default_factory=list)
    product_profile: ProductProfile | None = None
    positioning_source: PositioningSource
    risk_source: RiskSource
    trend_source: TrendSource
    competitor_source: CompetitorSource
    content_strategy_source: ContentStrategySource
    evidence_source: list[Evidence] = Field(default_factory=list)


class MemoryCandidate(BaseModel):
    candidate_id: str
    candidate_type: MemoryCandidateType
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
    scope: dict[str, Any] = Field(default_factory=dict)
    time_sensitivity: MemoryTimeSensitivity
    confidence: MemoryConfidence
    persist_recommendation: bool


class MemoryCandidateList(BaseModel):
    memory_candidates: list[MemoryCandidate] = Field(default_factory=list)


class MemoryScoreCard(BaseModel):
    candidate_id: str
    transferability_score: int = Field(ge=0, le=3)
    country_specificity_score: int = Field(ge=0, le=3)
    evidence_strength_score: int = Field(ge=0, le=3)
    novelty_score: int = Field(ge=0, le=3)
    scope_clarity_score: int = Field(ge=0, le=3)
    stability_score: int = Field(ge=0, le=3)
    score_reason_brief: str = ""


class MemoryScoreCardList(BaseModel):
    memory_scorecards: list[MemoryScoreCard] = Field(default_factory=list)


class MemoryDecision(BaseModel):
    candidate_id: str
    decision: MemoryDecisionType
    target_layer: Literal["none", "episodic", "pattern", "procedural"]
    existing_memory_id: int | None = None
    conflict_with_pattern_id: int | None = None
    reason: str = ""


class MemoryDecisionTrace(BaseModel):
    candidate_id: str
    hard_filter_result: str = "pass"
    duplicate_check_result: str = "none"
    conflict_check_result: str = "none"
    support_signal_count: int = 0
    final_score: float = 0.0
    final_decision: MemoryDecisionType | Literal["missing_scorecard"] = "discard"


class EpisodeMemoryLite(BaseModel):
    id: int
    market: str
    category: str
    subcategory: str | None = None
    memory_type: MemoryCandidateType
    statement: str
    confidence: Literal["low", "medium", "high"] = "medium"


class PatternMemoryLite(BaseModel):
    id: int
    market: str
    category: str | None = None
    subcategory: str | None = None
    pattern_type: PatternType
    scope_key: str
    statement: str
    confidence: Literal["low", "medium", "high"] = "medium"
    support_count: int = 0
    contradiction_count: int = 0
    freshness_score: float = 1.0


class ConflictPatternOption(BaseModel):
    pattern_id: int
    pattern_type: PatternType
    scope_key: str
    statement: str
    support_count: int = 0
    contradiction_count: int = 0
    confidence: MemoryConfidence = "medium"
    freshness_score: float = 1.0


class ConflictDetectionInput(BaseModel):
    candidate_id: str
    market: str
    category: str
    subcategory: str | None = None
    candidate_type: MemoryCandidateType
    candidate_statement: str
    candidate_scope: dict[str, Any] = Field(default_factory=dict)
    candidate_claim_types: list[str] = Field(default_factory=list)
    candidate_asset_types: list[str] = Field(default_factory=list)
    candidate_evidence_refs: list[str] = Field(default_factory=list)
    pattern_options: list[ConflictPatternOption] = Field(default_factory=list)


class ConflictVerdict(BaseModel):
    pattern_id: int | None = None
    is_conflict: bool = False
    conflict_type: Literal[
        "none",
        "stance_conflict",
        "scope_conflict",
        "evidence_conflict",
        "time_conflict",
    ] = "none"
    confidence: MemoryConfidence = "low"
    reason_brief: str = ""


class ConflictVerdictList(BaseModel):
    verdicts: list[ConflictVerdict] = Field(default_factory=list)
    best_conflict_pattern_id: int | None = None
    final_is_conflict: bool = False


class EpisodeMemorySchema(BaseModel):
    id: int | None = None
    market: str
    product_id: str | None = None
    platform: str | None = None
    category: str
    subcategory: str | None = None
    claim_types: list[str] = Field(default_factory=list)
    asset_types: list[str] = Field(default_factory=list)
    memory_type: MemoryCandidateType
    statement: str
    rationale: str | None = None
    applicability_scope: dict[str, Any] = Field(default_factory=dict)
    confidence: MemoryConfidence = "medium"
    novelty_score: float = 0.0
    reusable: bool = True
    country_specific: bool = True
    evidence_refs: list[str] = Field(default_factory=list)
    source_run_id: str | None = None
    created_at: datetime | None = None
    expires_at: datetime | None = None


class PatternMemorySchema(BaseModel):
    id: int | None = None
    market: str
    category: str | None = None
    subcategory: str | None = None
    pattern_type: PatternType
    scope_key: str
    statement: str
    support_episode_ids: list[int] = Field(default_factory=list)
    support_count: int = 0
    contradiction_count: int = 0
    confidence: MemoryConfidence = "medium"
    freshness_score: float = 1.0
    last_validated_at: datetime | None = None
    last_consolidated_at: datetime | None = None


class MemoryConflictSchema(BaseModel):
    id: int | None = None
    market: str
    pattern_id: int | None = None
    conflicting_episode_ids: list[int] = Field(default_factory=list)
    conflict_reason: str = ""
    status: Literal["open", "resolved", "ignored"] = "open"
    created_at: datetime | None = None


class ProceduralMemorySchema(BaseModel):
    id: int | None = None
    market: str
    category: str | None = None
    subcategory: str | None = None
    checklist: list[str] = Field(default_factory=list)
    preferred_reasoning_order: list[str] = Field(default_factory=list)
    high_risk_triggers: list[str] = Field(default_factory=list)
    last_updated: datetime | None = None


class CountryExpertSummarySchema(BaseModel):
    market: str = Field(description="主键，国家标识")
    analysis_count: int = Field(default=0, description="已分析商品数量")
    top_patterns: list[str] = Field(default_factory=list, description="Top 5 pattern 摘要")
    risk_summary: str = Field(default="", description="高频风险摘要")
    procedural_hint_text: str = Field(default="", description="专家工作策略摘要")
    category_patterns: dict[str, str] = Field(default_factory=dict, description="品类级偏好规律")
    last_updated: datetime | None = None


# Legacy schemas retained during migration.
class CountryAnalysisMemorySchema(BaseModel):
    id: int | None = None
    market: str
    product_id: str | None = None
    category: str | None = None
    memory_type: Literal["insight", "risk_pattern", "positioning"]
    content: str
    confidence: Literal["low", "medium", "high"] = "medium"
    evidence_source: str | None = None
    conflict_with: int | None = Field(default=None, description="与哪条记忆冲突（外键）")
    analysis_count: int = Field(default=1, description="被多少次分析验证")
    created_at: datetime | None = None
    expires_at: datetime | None = Field(default=None, description="趋势类记忆过期时间，None=不过期")


class CountryConsolidatedInsightSchema(BaseModel):
    id: int | None = None
    market: str
    category: str | None = Field(default=None, description="None=跨品类通用")
    insight: str
    confidence: Literal["low", "medium", "high"] = "medium"
    source_memory_ids: list[int] = Field(default_factory=list, description="来源记忆条目ID列表")
    validated_count: int = Field(default=0, description="被后续分析验证的次数")
    last_consolidated_at: datetime | None = None
