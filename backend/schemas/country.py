import re

from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Literal
from .evidence import Evidence
from .risk import CulturalRisk


def _contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", text or ""))


# ── 国家档案（静态知识，从 JSON 文件加载）──────────────────────────────────────

class CountryProfile(BaseModel):
    market: str
    market_name_local: str = ""
    platform_primary: str
    platform_secondary: str = ""
    currency: str
    language: str
    consumer_preferences: list[str]
    aesthetic_style: list[str]
    content_style: list[str]
    commerce_concerns: list[str]
    platform_notes: list[str]
    holiday_and_seasonality: list[str]
    local_keywords: list[str]
    risk_rules: list[dict]
    evidence_sources: list[str] = Field(default_factory=list)


# ── 总监分发给专家的任务包 ────────────────────────────────────────────────────

class CountryTaskPackage(BaseModel):
    market: str
    product_title: str
    category: str
    focus_areas: list[str] = Field(description="总监指定的重点分析方向")
    constraints: list[str] = Field(default_factory=list, description="总监指定的约束条件")
    country_profile: "CountryProfile | None" = Field(default=None, description="国家档案，运行时注入")


# ── 趋势匹配（rubric-based，不用数字公式）────────────────────────────────────

class TrendMatch(BaseModel):
    keyword: str
    keyword_local: str = Field(default="", description="目标语言关键词")
    relevance_level: Literal["low", "medium", "high"]
    relevance_reason: str = Field(description="为什么与该商品相关，需具体")
    growth_signal: Literal["declining", "stable", "rising", "viral"]
    purchase_intent_signal: Literal["low", "medium", "high"]
    cultural_fit_level: Literal["low", "medium", "high"]
    content_creation_feasibility: Literal["low", "medium", "high"]
    risk_flags: list[str] = Field(default_factory=list)
    overall_rating: Literal["low", "medium", "high"]
    overall_reason: str = Field(description="综合评级理由，1-2句具体说明")


# ── 竞品洞察 ──────────────────────────────────────────────────────────────────

class CompetitorInsights(BaseModel):
    purchase_motivations: list[str] = Field(description="竞品买家的购买动机")
    common_complaints: list[str] = Field(description="竞品常见差评主题")
    decision_barriers: list[str] = Field(description="阻碍购买的因素")
    differentiation_opportunities: list[str] = Field(description="可差异化的机会点")


# ── 短视频脚本 ────────────────────────────────────────────────────────────────

class ShortVideoScript(BaseModel):
    hook: str = Field(description="开场钩子，前3秒抓住注意力")
    scene_1: str
    scene_2: str
    scene_3: str
    voiceover: str = Field(description="旁白文案")
    caption: str = Field(description="字幕/标题文案")
    cta: str = Field(description="行动号召")
    visual_notes: str = Field(description="视觉拍摄建议")
    risk_notes: str = Field(default="", description="需要规避的视觉风险")


class LocalizedMarketAssets(BaseModel):
    target_language: str = Field(description="投放文案语言，如 en / ja / ar / fr / de")
    listing_title_local: str = Field(description="目标市场语言的最终投放标题")
    listing_bullets_local: list[str] = Field(description="目标市场语言的 5 条投放卖点")
    ad_keywords_local: list[str] = Field(description="目标市场语言的广告关键词，10-15个")
    short_video_script_local: ShortVideoScript = Field(description="目标市场语言的视频投放脚本")

    @field_validator("target_language")
    @classmethod
    def validate_single_language_code(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z]{2,4})?", value):
            raise ValueError("target_language must be a single language code such as en, ja, ar, fr, de")
        return value


# ── 国家专家输出（统一 Schema）────────────────────────────────────────────────

class CountryLaunchPlan(BaseModel):
    market: str
    market_fit_score: int = Field(ge=0, le=100, description="市场契合度评分 0-100")
    launch_priority: Literal["High", "Medium", "Low"]
    confidence_level: Literal["low", "medium", "high"] = Field(
        default="medium",
        description="整体结果置信度"
    )
    generation_status: Literal["complete", "fallback"] = Field(
        default="complete",
        description="是否为完整生成或降级生成"
    )
    generation_warnings: list[str] = Field(
        default_factory=list,
        description="生成过程中的警告信息，如国家专家失败后的降级说明"
    )

    # 定位
    primary_positioning: str = Field(description="核心定位方向，一句话")
    target_customer: str = Field(description="目标客群描述")
    top_selling_points: list[str] = Field(description="本地化后的核心卖点，3-5条")

    # 趋势与竞品
    trend_matches: list[TrendMatch]
    competitor_insights: CompetitorInsights

    # Listing 内容
    listing_title: str
    listing_bullets: list[str] = Field(description="5条 Listing 卖点")
    ad_keywords: list[str] = Field(description="广告关键词，10-15个")

    # 短视频脚本
    short_video_script: ShortVideoScript

    # 目标语投放资产
    localized_market_assets: LocalizedMarketAssets = Field(
        description="目标市场语言的最终投放文案与脚本"
    )

    # 风险与任务
    cultural_risks: list[CulturalRisk]
    required_asset_changes: list[str] = Field(description="需要补充或修改的素材清单")
    product_adjustment_suggestions: list[str] = Field(
        default_factory=list,
        description="产品本身的调整建议（可选）"
    )

    # 证据链
    evidence: list[Evidence] = Field(description="支撑关键建议的证据，必须填充")

    # 辩论追踪
    debate_round_added_at: int | None = Field(
        default=None,
        description="若某建议是辩论后新增/修改的，记录在第几轮"
    )

    @field_validator("listing_bullets")
    @classmethod
    def validate_listing_bullets_length(cls, value: list[str]) -> list[str]:
        if len(value) != 5:
            raise ValueError("listing_bullets must contain exactly 5 items")
        return value

    @field_validator("ad_keywords")
    @classmethod
    def validate_ad_keywords_length(cls, value: list[str]) -> list[str]:
        if not 8 <= len(value) <= 15:
            raise ValueError("ad_keywords must contain 8 to 15 items")
        return value

    @field_validator("evidence")
    @classmethod
    def validate_evidence_length(cls, value: list[Evidence]) -> list[Evidence]:
        if len(value) < 1:
            raise ValueError("evidence must contain at least 1 item")
        return value

    @field_validator("primary_positioning", "target_customer")
    @classmethod
    def validate_strategy_summary_language(cls, value: str) -> str:
        if value and not _contains_cjk(value):
            raise ValueError("strategy summary fields must be primarily in Chinese")
        return value

    @field_validator("top_selling_points")
    @classmethod
    def validate_top_selling_points_language(cls, value: list[str]) -> list[str]:
        if not value:
            return value
        invalid_items = [item for item in value if item and not _contains_cjk(item)]
        if invalid_items:
            raise ValueError("top_selling_points must be primarily in Chinese")
        return value

    @model_validator(mode="after")
    def validate_strategy_language_and_evidence(self) -> "CountryLaunchPlan":
        if self.generation_status == "fallback":
            return self
        if len(self.evidence) < 3:
            raise ValueError("evidence must contain at least 3 items")
        has_non_model_evidence = any(item.type != "model_inference" for item in self.evidence)
        if not has_non_model_evidence:
            raise ValueError("evidence must include at least one non-model_inference source")
        return self
