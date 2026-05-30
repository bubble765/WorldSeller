from __future__ import annotations

from backend.schemas.country import (
    CompetitorInsights,
    CountryLaunchPlan,
    LocalizedMarketAssets,
    ShortVideoScript,
)
from backend.schemas.evidence import Evidence
from backend.schemas.product import ProductProfile


def build_country_plan_fallback(
    *,
    market: str,
    profile: ProductProfile,
    reason: str,
) -> CountryLaunchPlan:
    warning = f"{market} 国家专家生成失败，已回退到低置信保守方案：{reason}"
    local_language = _default_language_for_market(market)
    return CountryLaunchPlan(
        market=market,
        market_fit_score=25,
        launch_priority="Low",
        confidence_level="low",
        generation_status="fallback",
        generation_warnings=[warning],
        primary_positioning="当前自动分析失败，建议仅做人工复核后的保守试水",
        target_customer="待人工复核后确认",
        top_selling_points=[
            "当前建议仅可作为人工复核起点",
            "优先核对当地合规与素材适配",
            "避免直接大规模投放",
        ],
        trend_matches=[],
        competitor_insights=CompetitorInsights(
            purchase_motivations=[],
            common_complaints=[],
            decision_barriers=["自动分析失败，未完成当地竞品研判"],
            differentiation_opportunities=[],
        ),
        listing_title=f"{profile.title}（需人工复核）",
        listing_bullets=[
            "当前为系统降级结果，禁止直接投放",
            "请优先核对国家市场契合度",
            "请人工补充当地竞品洞察",
            "请人工审查文化与平台合规",
            "请在确认素材后再生成正式文案",
        ],
        ad_keywords=[
            "人工复核",
            "保守试水",
            "低置信结果",
            "待补竞品",
            "待补趋势",
            "待补合规",
            "待补素材",
            "不可直接投放",
        ],
        short_video_script=ShortVideoScript(
            hook="当前脚本生成失败，需人工复核",
            scene_1="核对商品事实与卖点",
            scene_2="核对当地风险与禁用表达",
            scene_3="核对素材是否满足投放要求",
            voiceover="当前为系统降级产物，不建议直接用于投放。",
            caption="需人工复核后再上线",
            cta="完成人工复核后再继续",
            visual_notes="不要直接使用自动生成素材建议",
            risk_notes="高风险：当前国家方案未完整生成",
        ),
        localized_market_assets=LocalizedMarketAssets(
            target_language=local_language,
            listing_title_local="Manual review required before launch",
            listing_bullets_local=[
                "This market plan needs manual review.",
                "Trend analysis was not completed.",
                "Competitor review analysis was not completed.",
                "Compliance review must be checked manually.",
                "Do not launch before review is complete.",
            ],
            ad_keywords_local=[
                "manual review",
                "draft only",
                "not for launch",
                "compliance check",
                "trend review",
                "competitor review",
                "market check",
                "fallback plan",
            ],
            short_video_script_local=ShortVideoScript(
                hook="Manual review required",
                scene_1="Review product facts",
                scene_2="Review market compliance",
                scene_3="Review creative assets",
                voiceover="This fallback result is not ready for direct launch.",
                caption="Review before launch",
                cta="Complete manual review first",
                visual_notes="Use only after manual verification",
                risk_notes="Fallback output",
            ),
        ),
        cultural_risks=[],
        required_asset_changes=[
            "人工复核国家定位与目标客群",
            "人工补充趋势和竞品依据",
            "人工审查合规与素材风险",
        ],
        product_adjustment_suggestions=[
            "在正式上线前完成该市场的人工分析",
        ],
        evidence=[
            Evidence(
                type="system_fallback",
                source="country_expert_fallback",
                content=warning,
                confidence="high",
            )
        ],
    )


def _default_language_for_market(market: str) -> str:
    mapping = {
        "US": "en",
        "Japan": "ja",
        "France": "fr",
        "Germany": "de",
        "GCC": "ar",
    }
    return mapping.get(market, "en")
