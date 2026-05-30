from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from backend.schemas.global_plan import MemoryJobStatus
from backend.schemas.product import ProductInput


RunStatus = Literal["queued", "running", "completed", "failed", "canceled"]


class HealthResponse(BaseModel):
    status: str
    database_ready: bool
    chroma_ready: bool
    timestamp: datetime


class WorkflowRunCreateRequest(BaseModel):
    product_input: ProductInput
    enable_debate: bool = True
    run_label: str = ""


class ProductSummary(BaseModel):
    product_id: str
    title: str
    category: str
    created_at: datetime | None = None


class ProductDetail(ProductSummary):
    profile: dict = Field(default_factory=dict)


class ProductCreateRequest(BaseModel):
    product_input: ProductInput


class WorkflowRunSummary(BaseModel):
    run_id: str
    product_id: str = ""
    product_title: str = ""
    status: RunStatus
    enable_debate: bool
    run_dir: str = ""
    error_message: str = ""
    output_summary: dict = Field(default_factory=dict)
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class WorkflowRunDetail(WorkflowRunSummary):
    product_input: dict = Field(default_factory=dict)


class WorkflowRunResult(BaseModel):
    run: WorkflowRunDetail
    artifacts: dict = Field(default_factory=dict)


class WorkflowRunEventRecord(BaseModel):
    step_name: str
    status: str
    market: str = ""
    message: str = ""
    payload: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class WorkflowRunStatusResponse(BaseModel):
    run_id: str
    status: RunStatus
    error_message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    completed_steps: list[str] = Field(default_factory=list)
    active_steps: list[str] = Field(default_factory=list)
    failed_steps: list[str] = Field(default_factory=list)
    completed_markets: list[str] = Field(default_factory=list)
    fallback_markets: list[str] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    recent_events: list[WorkflowRunEventRecord] = Field(default_factory=list)


class RunTextArtifactsResponse(BaseModel):
    run_id: str
    report_md: str = ""
    debate_details_md: str = ""


class RunLogsResponse(BaseModel):
    run_id: str
    stdout_log: str = ""
    stderr_log: str = ""


class RunCountryPlansResponse(BaseModel):
    run_id: str
    country_plans: list[dict] = Field(default_factory=list)


class RunMemorySnapshotsResponse(BaseModel):
    run_id: str
    memory_market_snapshots: list[dict] = Field(default_factory=list)


class RunMemoryContextRecord(BaseModel):
    market: str
    retrieval_enabled: bool = False
    product_family: str = ""
    function_tags: list[str] = Field(default_factory=list)
    use_case_tags: list[str] = Field(default_factory=list)
    summary_chars: int = 0
    procedural_chars: int = 0
    pattern_card_count: int = 0
    episodic_card_count: int = 0
    kb_reference_chars: int = 0
    markdown_chars: int = 0
    summary_text: str = ""
    procedural_text: str = ""
    pattern_cards: list[str] = Field(default_factory=list)
    episodic_cards: list[str] = Field(default_factory=list)
    kb_reference_text: str = ""


class RunMemoryContextsResponse(BaseModel):
    run_id: str
    run_dir: str = ""
    items: list[RunMemoryContextRecord] = Field(default_factory=list)


class RunWebResearchRecord(BaseModel):
    market: str
    queries: list[str] = Field(default_factory=list)
    trend_results: list[dict] = Field(default_factory=list)
    policy_results: list[dict] = Field(default_factory=list)
    consumer_results: list[dict] = Field(default_factory=list)
    top_keywords: list[str] = Field(default_factory=list)
    top_certifications: list[str] = Field(default_factory=list)
    top_claims: list[str] = Field(default_factory=list)
    trend_summary_lines: list[str] = Field(default_factory=list)
    policy_summary_lines: list[str] = Field(default_factory=list)
    consumer_phrase_lines: list[str] = Field(default_factory=list)
    search_confidence: str = "medium"


class RunWebResearchResponse(BaseModel):
    run_id: str
    run_dir: str = ""
    items: list[RunWebResearchRecord] = Field(default_factory=list)


class FeatureFlagsResponse(BaseModel):
    enable_debate_default: bool
    enable_memory_retrieval: bool
    enable_memory_jobs: bool
    enable_country_web_research: bool
    web_search_provider: str = ""
    web_search_timeout_seconds: int = 0
    web_search_max_results_per_query: int = 0
    web_search_max_queries_per_market: int = 0


class ValidationSuiteCreateRequest(BaseModel):
    index_path: str = "data/products/validation/index.json"
    enable_debate: bool = False
    clusters: list[str] = Field(default_factory=list)
    limit: int = 0
    poll_interval: float = 3.0
    timeout_seconds: int = 1800
    workflow_timeout_seconds: int = 3600


class ValidationSuiteSummary(BaseModel):
    suite_id: str
    status: RunStatus
    suite_dir: str = ""
    index_path: str = ""
    error_message: str = ""
    output_summary: dict = Field(default_factory=dict)
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ValidationSuiteDetail(ValidationSuiteSummary):
    config: dict = Field(default_factory=dict)
    progress: list[dict] = Field(default_factory=list)


class ValidationSuiteArtifactsResponse(BaseModel):
    suite_id: str
    suite_dir: str = ""
    summary: dict = Field(default_factory=dict)
    summary_markdown: str = ""
    analysis: dict = Field(default_factory=dict)
    analysis_markdown: str = ""
    progress: list[dict] = Field(default_factory=list)


class ValidationSuiteProgressResponse(BaseModel):
    suite_id: str
    suite_dir: str = ""
    progress: list[dict] = Field(default_factory=list)


class MemoryJobQueryResponse(BaseModel):
    items: list[MemoryJobStatus] = Field(default_factory=list)


class ConflictStatusResponse(BaseModel):
    id: int
    market: str
    pattern_id: int | None = None
    status: str
    conflict_reason: str = ""
    conflicting_episode_ids: list[int] = Field(default_factory=list)


class MemoryEpisodeSummary(BaseModel):
    id: int
    market: str
    product_id: str = ""
    platform: str = ""
    category: str = ""
    subcategory: str = ""
    memory_type: str = ""
    statement: str = ""
    confidence: str = ""
    claim_types: list[str] = Field(default_factory=list)
    asset_types: list[str] = Field(default_factory=list)
    applicability_scope: dict = Field(default_factory=dict)
    evidence_refs: list[str] = Field(default_factory=list)
    source_run_id: str = ""
    created_at: datetime | None = None


class MemoryPatternSummary(BaseModel):
    id: int
    market: str
    category: str = ""
    subcategory: str = ""
    pattern_type: str = ""
    scope_key: str = ""
    statement: str = ""
    support_episode_ids: list[int] = Field(default_factory=list)
    support_count: int = 0
    contradiction_count: int = 0
    confidence: str = ""
    freshness_score: float = 0.0
    last_validated_at: datetime | None = None
    last_consolidated_at: datetime | None = None


class ProceduralMemorySummary(BaseModel):
    id: int
    market: str
    category: str = ""
    subcategory: str = ""
    checklist: list[str] = Field(default_factory=list)
    preferred_reasoning_order: list[str] = Field(default_factory=list)
    high_risk_triggers: list[str] = Field(default_factory=list)
    last_updated: datetime | None = None


class CountryMemoryOverviewResponse(BaseModel):
    market: str
    summary: dict = Field(default_factory=dict)
    procedural_layers: list[ProceduralMemorySummary] = Field(default_factory=list)
    top_patterns: list[MemoryPatternSummary] = Field(default_factory=list)
    open_conflicts: list[ConflictStatusResponse] = Field(default_factory=list)
