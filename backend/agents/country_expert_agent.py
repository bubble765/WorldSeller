"""
CountryExpertAgent: analyzes a CountryTaskPackage and produces a CountryLaunchPlan.
Supports prompt caching (Anthropic) for static system message.
Memory context (~600 tokens) is injected per call.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession
import chromadb

from backend.schemas.product import ProductProfile
from backend.schemas.country import CountryTaskPackage, CountryLaunchPlan
from backend.memory.retriever import retrieve_memory_context
from backend.research.country_web_research import run_country_web_research
from backend.research.schemas import CountryWebResearchBundle
from backend.skills.trend_matching import run as run_trend_matching
from backend.skills.competitor_review_mining import run as run_competitor_mining
from backend.skills.cultural_risk_review import run as run_cultural_risk
from backend.skills.localized_content import run as run_localized_content
from backend.utils.country_profile_conditioning import build_function_scope_guardrails
from backend.utils.gender_evidence import summarize_gender_evidence
from backend.utils.product_facets import (
    build_product_signature,
    infer_function_tags_from_text,
    infer_signature_from_text,
    signatures_conflict,
)
from backend.utils.llm_client import get_instructor_client, call_with_retry
from backend.config import settings

logger = logging.getLogger(__name__)

DATA_DIR = Path(settings.DATA_DIR)


def _load_json(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _select_offline_reviews_for_profile(profile: ProductProfile, reviews_data: dict) -> list[dict]:
    reviews = list(reviews_data.get("reviews", []) or [])
    if not reviews:
        return []

    product_sig = build_product_signature(
        title=profile.title,
        description=" ".join(
            [
                *list(getattr(profile, "core_functions", []) or []),
                *list(getattr(profile, "visual_features", []) or []),
                *list(getattr(profile, "selling_points_raw", [])[:5] or []),
            ]
        ),
        family_hint=getattr(profile, "product_family", None),
    )
    product_tags = {str(item) for item in getattr(profile, "function_tags", []) or [] if str(item)}

    category_text = " ".join(
        [
            str(reviews_data.get("product_category", "") or ""),
            str(reviews_data.get("data_source_note", "") or ""),
        ]
    ).strip()
    if category_text:
        category_sig = infer_signature_from_text(text=category_text)
        if signatures_conflict(product_sig, category_sig):
            logger.warning(
                "Skip offline competitor corpus due to category conflict: product=%s corpus=%s",
                profile.title,
                reviews_data.get("product_category", ""),
            )
            return []

        category_tags = infer_function_tags_from_text(category_text)
        if category_tags and not product_tags:
            logger.warning(
                "Skip offline competitor corpus due to unsupported function scope: product=%s corpus=%s tags=%s",
                profile.title,
                reviews_data.get("product_category", ""),
                sorted(category_tags),
            )
            return []
        if category_tags and product_tags and category_tags.isdisjoint(product_tags):
            logger.warning(
                "Skip offline competitor corpus due to function-tag mismatch: product=%s corpus=%s corpus_tags=%s product_tags=%s",
                profile.title,
                reviews_data.get("product_category", ""),
                sorted(category_tags),
                sorted(product_tags),
            )
            return []

    return reviews


def _write_memory_context_artifact(
    *,
    run_dir: Path | None,
    market: str,
    memory_context_text: str,
    retrieval_enabled: bool,
    product_family: str | None,
    function_tags: list[str],
    use_case_tags: list[str],
    summary_text: str,
    procedural_text: str,
    pattern_cards: list[str],
    episodic_cards: list[str],
    kb_reference_text: str,
) -> None:
    if run_dir is None:
        return
    market_key = market.lower().replace(" ", "_")
    artifact_dir = run_dir / "memory_contexts"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "market": market,
        "retrieval_enabled": retrieval_enabled,
        "product_family": product_family,
        "function_tags": function_tags,
        "use_case_tags": use_case_tags,
        "summary_chars": len(summary_text),
        "procedural_chars": len(procedural_text),
        "pattern_card_count": len(pattern_cards),
        "episodic_card_count": len(episodic_cards),
        "kb_reference_chars": len(kb_reference_text),
        "markdown_chars": len(memory_context_text),
        "summary_text": summary_text,
        "procedural_text": procedural_text,
        "pattern_cards": pattern_cards,
        "episodic_cards": episodic_cards,
        "kb_reference_text": kb_reference_text,
    }
    (artifact_dir / f"{market_key}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (artifact_dir / f"{market_key}.md").write_text(memory_context_text, encoding="utf-8")


def _write_web_research_artifact(
    *,
    run_dir: Path | None,
    market: str,
    bundle: CountryWebResearchBundle,
) -> None:
    if run_dir is None:
        return
    market_key = market.lower().replace(" ", "_")
    artifact_dir = run_dir / "web_research"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / f"{market_key}.json").write_text(
        json.dumps(bundle.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (artifact_dir / f"{market_key}.md").write_text(bundle.as_markdown(), encoding="utf-8")


async def run_country_expert(
    task: CountryTaskPackage,
    profile: ProductProfile,
    session: AsyncSession,
    chroma_client: chromadb.PersistentClient,
    *,
    run_dir: Path | None = None,
) -> CountryLaunchPlan:
    """
    Full pipeline for one market:
    1. Load local data (trends, reviews)
    2. Retrieve memory context
    3. Run skills: trend_matching, competitor_mining, cultural_risk, localized_content
    4. LLM synthesis → CountryLaunchPlan
    """
    market = task.country_profile.market
    market_key = market.lower().replace(" ", "_")
    logger.info("[%s] CountryExpertAgent start", market)

    # Load offline data
    trends_data = _load_json(DATA_DIR / "trends" / f"{market_key}.trends.json")
    reviews_data = _load_json(DATA_DIR / "competitor_reviews" / f"{market_key}.reviews.json")

    trends = trends_data.get("trends", [])
    reviews = _select_offline_reviews_for_profile(profile, reviews_data)
    logger.info("[%s] Offline data loaded: trends=%d reviews=%d", market, len(trends), len(reviews))

    claim_types = list(profile.risk_sensitive_declarations.keys())[:3]
    asset_types = [key for key, enabled in profile.modifiable_assets.items() if enabled][:3]

    # Retrieve memory context
    if settings.ENABLE_MEMORY_RETRIEVAL:
        logger.info("[%s] Retrieving memory context", market)
        memory_context = await retrieve_memory_context(
            market=market,
            category=task.category,
            session=session,
            chroma_client=chroma_client,
            product_title=profile.title,
            subcategory=profile.subcategory or None,
            product_family=getattr(profile, "product_family", None),
            product_family_secondary=list(getattr(profile, "product_family_secondary", []) or []),
            claim_types=claim_types,
            asset_types=asset_types,
            function_tags=list(getattr(profile, "function_tags", []) or []),
            use_case_tags=list(getattr(profile, "use_case_tags", []) or []),
            core_functions=list(getattr(profile, "core_functions", []) or []),
            visual_features=list(getattr(profile, "visual_features", []) or []),
            platform=task.country_profile.platform_primary,
        )
    else:
        from backend.memory.retriever import MemoryContext

        memory_context = MemoryContext()
    logger.info(
        "[%s] Memory context ready: summary_chars=%d procedural_chars=%d pattern_cards=%d episodic_cards=%d",
        market,
        len(memory_context.summary_text),
        len(memory_context.procedural_text),
        len(memory_context.pattern_cards),
        len(memory_context.episodic_cards),
    )

    if settings.ENABLE_COUNTRY_WEB_RESEARCH:
        logger.info("[%s] Running live web research", market)
        web_research = await run_country_web_research(
            market=market,
            language=task.country_profile.language,
            product_title=profile.title,
            product_family=getattr(profile, "product_family", "") or "",
            function_tags=list(getattr(profile, "function_tags", []) or []),
            use_case_tags=list(getattr(profile, "use_case_tags", []) or []),
        )
    else:
        web_research = CountryWebResearchBundle(market=market)
    logger.info(
        "[%s] Live web research ready: queries=%d trend_lines=%d policy_lines=%d consumer_lines=%d",
        market,
        len(web_research.queries),
        len(web_research.trend_summary_lines),
        len(web_research.policy_summary_lines),
        len(web_research.consumer_phrase_lines),
    )

    # Run skills
    trend_live_text = "\n".join(
        [*web_research.trend_summary_lines[:3], *web_research.consumer_phrase_lines[:2]]
    )
    policy_live_text = "\n".join(web_research.policy_summary_lines[:2])
    logger.info("[%s] Running trend matching", market)
    trend_matches = await run_trend_matching(profile, market, trends, trend_live_text)
    logger.info("[%s] Trend matching ready: matches=%d", market, len(trend_matches))
    logger.info("[%s] Running competitor mining", market)
    competitor_insights_obj = await run_competitor_mining(profile, market, reviews)
    competitor_insights = competitor_insights_obj.model_dump() if hasattr(competitor_insights_obj, "model_dump") else competitor_insights_obj
    logger.info("[%s] Competitor mining ready", market)
    gender_evidence = summarize_gender_evidence(
        product_title=profile.title,
        product_family=getattr(profile, "product_family", "") or "",
        core_functions=list(getattr(profile, "core_functions", []) or []),
        visual_features=list(getattr(profile, "visual_features", []) or []),
        selling_points_raw=list(getattr(profile, "selling_points_raw", []) or []),
        trend_matches=trend_matches,
        competitor_insights=competitor_insights,
        web_research=web_research,
    )
    memory_context_text = memory_context.as_markdown()
    memory_skill_text = memory_context.as_skill_markdown()
    _write_web_research_artifact(
        run_dir=run_dir,
        market=market,
        bundle=web_research,
    )
    _write_memory_context_artifact(
        run_dir=run_dir,
        market=market,
        memory_context_text=memory_context_text,
        retrieval_enabled=settings.ENABLE_MEMORY_RETRIEVAL,
        product_family=getattr(profile, "product_family", None),
        function_tags=list(getattr(profile, "function_tags", []) or []),
        use_case_tags=list(getattr(profile, "use_case_tags", []) or []),
        summary_text=memory_context.summary_text,
        procedural_text=memory_context.procedural_text,
        pattern_cards=memory_context.pattern_cards,
        episodic_cards=memory_context.episodic_cards,
        kb_reference_text=memory_context.kb_reference_text,
    )
    logger.info("[%s] Running cultural risk review", market)
    cultural_risks = await run_cultural_risk(
        profile,
        task.country_profile,
        task,
        memory_skill_text,
        policy_live_text,
    )
    logger.info("[%s] Cultural risk review ready: risks=%d", market, len(cultural_risks))
    logger.info("[%s] Running localized content generation", market)
    content = await run_localized_content(
        profile, task.country_profile, trend_matches, competitor_insights, memory_skill_text, gender_evidence
    )
    content_dict = content.model_dump() if hasattr(content, "model_dump") else content
    logger.info("[%s] Localized content ready", market)

    # Final synthesis: assemble CountryLaunchPlan via LLM
    client, cfg = get_instructor_client("country_expert")

    system_msg = f"""你是 {market} 市场的跨境电商本地化专家。
你需要综合商品分析、趋势数据、竞品洞察、文化风险和记忆上下文，生成完整的市场上线方案。

强约束：
1. 最终给用户看的策略内容尽量以中文表达，方便统一阅读。
2. 专有名词、认证名、平台名、关键词原文、法规名、技术术语在更准确时可保留原文。
3. localized_market_assets 下的字段必须使用目标市场语言，且是可直接投放的最终文案。
4. 不要为了“全中文”牺牲准确性，难以自然翻译的术语保留原文即可。
5. 不得把未被当前商品 function_tags、认证或不可修改事实支持的能力包装成既有卖点。
6. primary_positioning、target_customer、top_selling_points 这三个字段必须以中文输出；可以夹带少量专有名词原文，但整句不得写成法语、英语、德语、日语或阿拉伯语。
7. 性别定位必须服从 Gender Evidence：只有当 allow_gendered_positioning=yes 时，才能把商品写成女士/男士或对应目标语性别词；否则必须保持中性。

要求具体、可执行、有文化洞察深度。"""

    user_content = f"""
## Product Profile
{json.dumps(profile.model_dump(), ensure_ascii=False, indent=2)}

## Country Profile
{json.dumps(task.country_profile.model_dump(), ensure_ascii=False, indent=2)}

## Trend Matches
{json.dumps([t.model_dump() for t in trend_matches], ensure_ascii=False, indent=2)}

## Competitor Insights
{json.dumps(competitor_insights, ensure_ascii=False, indent=2)}

## Cultural Risks
{json.dumps([r.model_dump() for r in cultural_risks], ensure_ascii=False, indent=2)}

## Localized Content
{json.dumps(content_dict, ensure_ascii=False, indent=2)}

## Memory Context
{memory_context_text}

## Live Web Research
{web_research.as_markdown()}

## Gender Evidence
{gender_evidence.as_markdown()}

## Function Scope Guardrails
{build_function_scope_guardrails(profile)}

## 任务
    为 {market} 市场生成完整的 CountryLaunchPlan。
    - market_fit_score：0-100 整数，基于趋势契合度 + 文化适配度 + 竞争定位
    - launch_priority：High / Medium / Low（必须使用这三个值之一）
	    - 填写所有字段，包括 listing_title、listing_bullets（5条）、ad_keywords（8-12个）、
	      short_video_script、localized_market_assets、product_adjustment_suggestions、required_asset_changes
	    - 策略字段优先用中文表达，但专有名词、认证名、平台名、关键词原文、法规名、技术术语可以保留原文
	    - 其中 primary_positioning、target_customer、top_selling_points 必须明确写成中文，不能直接输出法语/英语/德语/日语/阿拉伯语整句
	    - localized_market_assets：必须使用 {task.country_profile.language} 生成最终投放文案
	    - evidence：至少引用 3 个证据来源
	    - Memory Context 只作为历史提醒，不能覆盖当前商品事实、当前趋势、当前竞品和当前风险证据
	    - 如果当前商品与历史经验不一致，以当前商品和当前证据为准
        - 若 Gender Evidence 中 allow_gendered_positioning=no，不得把局部评论或零散关键词上升为女士/男士定位
    - 若当前商品没有 uv_protection 证据，禁止输出任何 UV/UPF/防晒/皮肤科背书/基金会背书类正向卖点
    """

    messages = [
        {"role": "user", "content": user_content},
    ]

    # For Anthropic, inject cache_control on system message
    provider = settings.LLM_PROVIDER
    if provider == "anthropic":
        cfg["system"] = [{"type": "text", "text": system_msg, "cache_control": {"type": "ephemeral"}}]
    else:
        messages = [{"role": "system", "content": system_msg}] + messages

    logger.info("[%s] Running final CountryLaunchPlan synthesis", market)
    plan = await call_with_retry(client, CountryLaunchPlan, messages, **cfg)
    logger.info("[%s] CountryLaunchPlan generated. market_fit_score=%s", market, plan.market_fit_score)
    return plan
