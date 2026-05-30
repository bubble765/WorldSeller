from sqlalchemy import Column, Integer, String, Text, DateTime, Float, ForeignKey
from sqlalchemy.orm import DeclarativeBase
from datetime import datetime


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"

    id = Column(String, primary_key=True)          # product_id
    title = Column(String, nullable=False)
    category = Column(String, nullable=False)
    profile_json = Column(Text, nullable=False)    # ProductProfile JSON
    created_at = Column(DateTime, default=datetime.utcnow)


class CountryAnalysisMemory(Base):
    __tablename__ = "country_analysis_memory"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=True)
    category = Column(String, nullable=True, index=True)
    memory_type = Column(String, nullable=False)   # insight | risk_pattern | positioning
    content = Column(Text, nullable=False)
    confidence = Column(String, default="medium")  # low | medium | high
    evidence_source = Column(String, nullable=True)
    conflict_with = Column(Integer, ForeignKey("country_analysis_memory.id"), nullable=True)
    analysis_count = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)   # NULL = 不过期


class CountryConsolidatedInsight(Base):
    __tablename__ = "country_consolidated_insights"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    category = Column(String, nullable=True)       # NULL = 跨品类通用
    insight = Column(Text, nullable=False)
    confidence = Column(String, default="medium")
    source_memory_ids = Column(Text, default="[]") # JSON array of int IDs
    validated_count = Column(Integer, default=0)
    last_consolidated_at = Column(DateTime, default=datetime.utcnow)


class CountryEpisodeMemory(Base):
    __tablename__ = "country_episode_memory"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=True)
    platform = Column(String, nullable=True, index=True)
    category = Column(String, nullable=False, index=True)
    subcategory = Column(String, nullable=True, index=True)
    claim_types = Column(Text, default="[]")          # JSON array
    asset_types = Column(Text, default="[]")          # JSON array
    memory_type = Column(String, nullable=False, index=True)
    statement = Column(Text, nullable=False)
    rationale = Column(Text, nullable=True)
    applicability_scope = Column(Text, default="{}")  # JSON object
    confidence = Column(String, default="medium")
    novelty_score = Column(Float, default=0.0)
    reusable = Column(Integer, default=1)
    country_specific = Column(Integer, default=1)
    evidence_refs = Column(Text, default="[]")        # JSON array
    source_run_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)


class CountryPatternMemory(Base):
    __tablename__ = "country_pattern_memory"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    category = Column(String, nullable=True, index=True)
    subcategory = Column(String, nullable=True, index=True)
    pattern_type = Column(String, nullable=False, index=True)
    scope_key = Column(String, nullable=False, index=True)
    statement = Column(Text, nullable=False)
    support_episode_ids = Column(Text, default="[]")  # JSON array of int IDs
    support_count = Column(Integer, default=0)
    contradiction_count = Column(Integer, default=0)
    confidence = Column(String, default="medium")
    freshness_score = Column(Float, default=1.0)
    last_validated_at = Column(DateTime, nullable=True)
    last_consolidated_at = Column(DateTime, default=datetime.utcnow)


class CountryMemoryConflict(Base):
    __tablename__ = "country_memory_conflicts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    pattern_id = Column(Integer, ForeignKey("country_pattern_memory.id"), nullable=True)
    conflicting_episode_ids = Column(Text, default="[]")  # JSON array of int IDs
    conflict_reason = Column(Text, default="")
    status = Column(String, default="open")               # open | resolved | ignored
    created_at = Column(DateTime, default=datetime.utcnow)


class CountryProceduralMemory(Base):
    __tablename__ = "country_procedural_memory"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String, nullable=False, index=True)
    category = Column(String, nullable=True, index=True)
    subcategory = Column(String, nullable=True, index=True)
    checklist_json = Column(Text, default="[]")
    preferred_reasoning_order = Column(Text, default="[]")
    high_risk_triggers = Column(Text, default="[]")
    last_updated = Column(DateTime, default=datetime.utcnow)


class CountryExpertSummary(Base):
    __tablename__ = "country_expert_summary"

    market = Column(String, primary_key=True)      # 国家标识，主键
    analysis_count = Column(Integer, default=0)
    # Legacy columns retained during migration.
    top_insights = Column(Text, default="[]")      # JSON array，Top5洞察，~150 tokens
    common_risk_summary = Column(Text, default="") # 最常见3类风险，~100 tokens
    category_patterns = Column(Text, default="{}") # JSON object，品类偏好规律，~50 tokens
    # New summary surface columns.
    top_patterns = Column(Text, default="[]")
    risk_summary = Column(Text, default="")
    procedural_hint_text = Column(Text, default="")
    scoped_summaries = Column(Text, default="{}")  # JSON object keyed by category/subcategory scope
    last_updated = Column(DateTime, default=datetime.utcnow)


class CountryMemoryJob(Base):
    __tablename__ = "country_memory_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(String, nullable=False, unique=True, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=True, index=True)
    market = Column(String, nullable=False, index=True)
    category = Column(String, nullable=True, index=True)
    status = Column(String, default="queued", index=True)  # queued | running | completed | failed | canceled
    error_message = Column(Text, default="")
    decision_summary = Column(Text, default="{}")
    platform = Column(String, nullable=True)
    product_profile_json = Column(Text, default="{}")
    country_plan_json = Column(Text, default="{}")
    run_dir = Column(Text, nullable=True)
    attempt_count = Column(Integer, default=0)
    max_attempts = Column(Integer, default=2)
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, nullable=False, unique=True, index=True)
    product_id = Column(String, nullable=True, index=True)
    product_title = Column(String, nullable=True)
    status = Column(String, default="queued", index=True)  # queued | running | completed | failed | canceled
    enable_debate = Column(Integer, default=1)
    product_input_json = Column(Text, default="{}")
    run_dir = Column(Text, nullable=True)
    error_message = Column(Text, default="")
    process_id = Column(Integer, nullable=True)
    output_summary_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class WorkflowRunEvent(Base):
    __tablename__ = "workflow_run_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, nullable=False, index=True)
    step_name = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)  # started | completed | failed | skipped
    market = Column(String, nullable=True, index=True)
    message = Column(Text, default="")
    payload_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ValidationSuiteRun(Base):
    __tablename__ = "validation_suite_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    suite_id = Column(String, nullable=False, unique=True, index=True)
    status = Column(String, default="queued", index=True)  # queued | running | completed | failed | canceled
    index_path = Column(Text, nullable=True)
    suite_dir = Column(Text, nullable=True)
    config_json = Column(Text, default="{}")
    error_message = Column(Text, default="")
    process_id = Column(Integer, nullable=True)
    output_summary_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
