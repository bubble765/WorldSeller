from pydantic import BaseModel, Field
from typing import Literal
from .evidence import Evidence


# ── 辩论单轮记录 ──────────────────────────────────────────────────────────────

class CountryResponse(BaseModel):
    market: str
    original_recommendation: str = Field(description="辩论前的建议")
    revised_recommendation: str = Field(description="辩论后的建议，若无修改则与原始相同")
    revision_reason: str = Field(default="", description="修改原因，若无修改则为空")
    was_revised: bool = Field(default=False, description="是否被辩论修正")
    revised_launch_priority: Literal["High", "Medium", "Low"] | None = Field(
        default=None,
        description="若辩论后调整了优先级，则记录新值"
    )
    revised_market_fit_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="若辩论后调整了市场契合度，则记录新值"
    )
    revised_primary_positioning: str | None = Field(
        default=None,
        description="若辩论后调整核心定位，则记录新值"
    )
    revised_required_asset_changes: list[str] | None = Field(
        default=None,
        description="若辩论后调整素材动作，则记录新值"
    )
    revised_product_adjustment_suggestions: list[str] | None = Field(
        default=None,
        description="若辩论后调整产品调整建议，则记录新值"
    )


class DebateRound(BaseModel):
    round_num: int = Field(ge=1, le=4)
    director_question: str = Field(description="总监的追问或质疑")
    country_responses: list[CountryResponse]
    consensus_reached: bool = Field(default=False)
    round_summary: str = Field(default="", description="本轮辩论的关键结论")


# ── 市场优先级 ────────────────────────────────────────────────────────────────

class MarketPriority(BaseModel):
    market: str
    priority_rank: int = Field(ge=1, le=5, description="优先级排名，1最高")
    launch_priority: Literal["High", "Medium", "Low"]
    market_fit_score: int = Field(ge=0, le=100)
    rationale: str = Field(description="优先级裁决理由，需具体")
    key_risks: list[str] = Field(description="该市场的主要风险")
    quick_wins: list[str] = Field(description="可快速执行的动作")


# ── 一周执行计划 ──────────────────────────────────────────────────────────────

class WeeklyTask(BaseModel):
    day: str = Field(description="如 Day 1-2, Day 3-4")
    tasks: list[str]
    owner: str = Field(default="seller", description="执行方：seller / agency / platform")
    priority: Literal["must", "should", "nice_to_have"] = "must"


class WeeklyExecutionPlan(BaseModel):
    focus_markets: list[str] = Field(description="本周重点推进的市场")
    tasks: list[WeeklyTask]
    deferred_markets: list[str] = Field(default_factory=list, description="暂缓推进的市场")
    deferred_reason: str = Field(default="", description="暂缓原因")


class MemoryJobStatus(BaseModel):
    job_id: str
    market: str
    status: Literal["queued", "running", "completed", "completed_partial", "failed", "canceled"]
    error_message: str = ""
    attempt_count: int = 0
    max_attempts: int = 0
    decision_summary: dict = Field(default_factory=dict)
    product_id: str = ""
    run_dir: str = ""


class WorkflowWarning(BaseModel):
    code: str
    message: str
    market: str = ""


# ── 全球上市方案（最终输出）──────────────────────────────────────────────────

class GlobalLaunchPlan(BaseModel):
    product_id: str
    product_title: str

    # 市场优先级排序
    market_priorities: list[MarketPriority]

    # 辩论历史（完整4轮，UI 可展开）
    debate_history: list[DebateRound]

    # 一周执行计划
    weekly_execution_plan: WeeklyExecutionPlan

    # 全局洞察
    cross_market_insights: list[str] = Field(
        default_factory=list,
        description="跨市场共性洞察，如多国共同的差评主题"
    )

    # 证据链
    evidence: list[Evidence] = Field(default_factory=list)

    # 元数据
    total_workflow_seconds: float | None = None
    debate_rounds_completed: int = Field(default=0, ge=0, le=4)
    memory_jobs: list[MemoryJobStatus] = Field(default_factory=list)
    partial_failure: bool = False
    warnings: list[WorkflowWarning] = Field(default_factory=list)
