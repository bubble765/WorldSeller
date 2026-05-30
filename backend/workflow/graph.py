"""
LangGraph workflow: product_node → country_experts_node (parallel) → [debate_node →] global_plan_node
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import TypedDict, Optional, Any

from langgraph.graph import StateGraph, END
from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from backend.schemas.product import ProductInput, ProductProfile
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import GlobalLaunchPlan, DebateRound
from backend.agents.product_agent import run_product_agent
from backend.agents.country_expert_agent import run_country_expert
from backend.agents.director_agent import run_debate
from backend.config import settings
from backend.db.models import Product
from backend.db.session import AsyncSessionLocal, commit_with_retry
from backend.memory.seed_loader import load_seeds
from backend.workflow.fallbacks import build_country_plan_fallback
from backend.workflow.progress import append_workflow_event, update_workflow_run_summary
from backend.workflow.runtime import clear_workflow_runtime, get_workflow_runtime, register_workflow_runtime

import chromadb

logger = logging.getLogger(__name__)

MAX_CONCURRENT_LLM_CALLS = 3
DEFAULT_TARGET_MARKETS = ["US", "Japan", "France", "Germany", "GCC"]
COUNTRY_EXPERT_MAX_ATTEMPTS = 2
WORKFLOW_INTERRUPT_AFTER = [
    "product_node",
    "country_experts_node",
    "debate_node",
    "skip_debate_node",
    "global_plan_node",
]


class WorkflowState(TypedDict):
    raw_input: ProductInput
    product_profile: Optional[ProductProfile]
    product_id: Optional[str]
    country_plans: list
    debate_history: list
    final_plans: list
    global_plan: Optional[GlobalLaunchPlan]
    memory_jobs: list
    enable_debate: bool
    run_dir: str
    run_id: str
    workflow_warnings: list


def _get_runtime(state: WorkflowState):
    return get_workflow_runtime(state.get("run_id", ""))


def _get_session(state: WorkflowState) -> AsyncSession | None:
    return _get_runtime(state).session


def _get_chroma_client(state: WorkflowState) -> object | None:
    return _get_runtime(state).chroma_client


def _get_run_dir(state: WorkflowState) -> Path | None:
    run_dir = state.get("run_dir") or ""
    return Path(run_dir) if run_dir else _get_runtime(state).run_dir


def _has_explicit_target_markets(product_input: ProductInput) -> bool:
    return bool([item.strip() for item in product_input.target_markets if item and item.strip()])


def _resolve_analysis_mode(product_input: ProductInput) -> str:
    return "targeted" if _has_explicit_target_markets(product_input) else "exploratory"


async def product_node(state: WorkflowState) -> dict:
    logger.info("=== ProductNode: analyzing product ===")
    session = _get_session(state)
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "product_node",
            "workflow_status_hint": "analyzing_product",
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
        },
    )
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="product_node",
        status="started",
        message="商品理解开始",
    )
    profile = await run_product_agent(state["raw_input"])
    if session:
        product_row = Product(
            id=profile.product_id,
            title=profile.title,
            category=profile.category,
            profile_json=json.dumps(profile.model_dump(), ensure_ascii=False),
        )
        await session.merge(product_row)
        await commit_with_retry(session)
        logger.info("Product persisted: %s", profile.product_id)
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="product_node",
        status="completed",
        message="商品理解完成",
        payload={"product_id": profile.product_id, "category": profile.category},
    )
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "country_experts_node",
            "workflow_status_hint": "dispatching_country_experts",
            "product_id": profile.product_id,
            "product_category": profile.category,
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
        },
    )
    return {"product_profile": profile, "product_id": profile.product_id}


async def country_experts_node(state: WorkflowState) -> dict:
    session = _get_session(state)
    run_dir = _get_run_dir(state)
    chroma_client = _get_chroma_client(state)
    target_markets = _resolve_target_markets(state["raw_input"])
    logger.info("=== CountryExpertsNode: parallel fan-out to %d markets ===", len(target_markets))
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_LLM_CALLS)
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "country_experts_node",
            "workflow_status_hint": "country_experts_running",
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
            "target_market_count": len(target_markets),
            "completed_market_count": 0,
            "fallback_market_count": 0,
            "completed_markets": [],
        },
    )
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="country_experts_node",
        status="started",
        message=f"开始并行分析 {len(target_markets)} 个市场",
        payload={"target_markets": target_markets},
    )

    from backend.schemas.country import CountryProfile, CountryTaskPackage
    from backend.config import settings
    from backend.utils.country_profile_conditioning import condition_country_profile
    failure_records: list[dict] = []
    workflow_warnings: list[dict] = []

    async def run_one(market: str) -> Optional[CountryLaunchPlan]:
        async with semaphore:
            last_error: Exception | None = None
            async with AsyncSessionLocal() as event_session:
                await append_workflow_event(
                    event_session,
                    run_id=state.get("run_id", ""),
                    step_name="country_expert",
                    status="started",
                    market=market,
                    message=f"{market} 国家专家开始分析",
                )
            for attempt in range(1, COUNTRY_EXPERT_MAX_ATTEMPTS + 1):
                try:
                    market_key = market.lower().replace(" ", "_")
                    profile_path = Path(settings.COUNTRIES_DIR) / f"{market_key}.profile.json"
                    raw_country_profile = CountryProfile(**json.loads(profile_path.read_text(encoding="utf-8")))
                    country_profile = condition_country_profile(raw_country_profile, state["product_profile"])
                    task = CountryTaskPackage(
                        market=market,
                        product_title=state["product_profile"].title,
                        category=state["product_profile"].category,
                        focus_areas=["market_fit", "cultural_adaptation", "content_strategy"],
                        constraints=[],
                        country_profile=country_profile,
                    )
                    async with AsyncSessionLocal() as country_session:
                        plan = await run_country_expert(
                            task=task,
                            profile=state["product_profile"],
                            session=country_session,
                            chroma_client=chroma_client,
                            run_dir=run_dir,
                        )
                    logger.info("[%s] CountryExpertAgent succeeded on attempt %d", market, attempt)
                    async with AsyncSessionLocal() as event_session:
                        await append_workflow_event(
                            event_session,
                            run_id=state.get("run_id", ""),
                            step_name="country_expert",
                            status="completed",
                            market=market,
                            message=f"{market} 国家专家分析完成",
                            payload={"attempt": attempt, "market_fit_score": plan.market_fit_score},
                        )
                    return plan
                except Exception as e:
                    last_error = e
                    logger.warning("[%s] CountryExpertAgent attempt %d/%d failed: %s", market, attempt, COUNTRY_EXPERT_MAX_ATTEMPTS, e)
                    if attempt < COUNTRY_EXPERT_MAX_ATTEMPTS:
                        await asyncio.sleep(float(attempt))

            logger.error("[%s] CountryExpertAgent failed after %d attempts: %s", market, COUNTRY_EXPERT_MAX_ATTEMPTS, last_error, exc_info=True)
            failure_reason = str(last_error) if last_error else "unknown_error"
            fallback_plan = build_country_plan_fallback(
                market=market,
                profile=state["product_profile"],
                reason=failure_reason,
            )
            failure_records.append(
                {
                    "market": market,
                    "error": failure_reason,
                    "fallback_applied": True,
                }
            )
            workflow_warnings.append(
                {
                    "code": "country_expert_fallback",
                    "market": market,
                    "message": fallback_plan.generation_warnings[0],
                }
            )
            async with AsyncSessionLocal() as event_session:
                await append_workflow_event(
                    event_session,
                    run_id=state.get("run_id", ""),
                    step_name="country_expert",
                    status="failed",
                    market=market,
                    message=f"{market} 国家专家失败，已生成降级方案",
                    payload={"error": failure_reason, "fallback_applied": True},
                )
            return fallback_plan

    results = await asyncio.gather(*[run_one(m) for m in target_markets])
    plans = [p for p in results if p is not None]
    logger.info("CountryExpertsNode: %d/%d plans produced", len(plans), len(target_markets))

    # 保存国家专家结果到 run_dir
    if run_dir:
        cache_path = run_dir / "country_plans.json"
        cache_path.write_text(
            json.dumps([p.model_dump() for p in plans], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Country plans cached to %s", cache_path)
        if failure_records:
            failure_path = run_dir / "country_plan_failures.json"
            failure_path.write_text(
                json.dumps(failure_records, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.warning("Country expert failures written to %s", failure_path)
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="country_experts_node",
        status="completed",
        message="国家专家分析完成",
        payload={
            "completed_markets": [plan.market for plan in plans],
            "fallback_count": len(workflow_warnings),
        },
    )
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
            "target_market_count": len(target_markets),
            "completed_market_count": len(plans),
            "fallback_market_count": len(workflow_warnings),
            "completed_markets": [plan.market for plan in plans],
        },
    )

    return {"country_plans": plans, "workflow_warnings": workflow_warnings}


async def debate_node(state: WorkflowState) -> dict:
    logger.info("=== DebateNode: director-led debate ===")
    session = _get_session(state)
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "debate_node",
            "workflow_status_hint": "director_debate_running",
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
            "completed_market_count": len(state["country_plans"]),
            "completed_markets": [plan.market for plan in state["country_plans"]],
        },
    )
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="debate_node",
        status="started",
        message="总监辩论开始",
    )
    final_plans, debate_history = await run_debate(state["country_plans"])
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="debate_node",
        status="completed",
        message="总监辩论完成",
        payload={"rounds_completed": len(debate_history)},
    )
    return {"final_plans": final_plans, "debate_history": debate_history}


async def skip_debate_node(state: WorkflowState) -> dict:
    """跳过辩论，直接把 country_plans 作为 final_plans。"""
    logger.info("=== SkipDebate: debate disabled, using country plans directly ===")
    logger.info("SkipDebate received %d country plans", len(state["country_plans"]))
    session = _get_session(state)
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="debate_node",
        status="skipped",
        message="已跳过总监辩论" if _resolve_analysis_mode(state["raw_input"]) == "exploratory" else "定向模式已跳过总监辩论",
    )
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "global_plan_node",
            "workflow_status_hint": "debate_skipped" if _resolve_analysis_mode(state["raw_input"]) == "exploratory" else "targeted_plans_ready",
            "analysis_mode": _resolve_analysis_mode(state["raw_input"]),
            "completed_market_count": len(state["country_plans"]),
            "completed_markets": [plan.market for plan in state["country_plans"]],
        },
    )
    return {"final_plans": state["country_plans"], "debate_history": []}


async def global_plan_node(state: WorkflowState) -> dict:
    logger.info("=== GlobalPlanNode: assembling GlobalLaunchPlan ===")
    session = _get_session(state)
    run_dir = _get_run_dir(state)
    analysis_mode = _resolve_analysis_mode(state["raw_input"])
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "current_step": "global_plan_node",
            "workflow_status_hint": "assembling_global_plan",
            "analysis_mode": analysis_mode,
            "completed_market_count": len(state["final_plans"]),
            "completed_markets": [plan.market for plan in state["final_plans"]],
            "fallback_market_count": len(state.get("workflow_warnings", [])),
        },
    )
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="global_plan_node",
        status="started",
        message="全局计划生成开始",
    )
    logger.info(
        "GlobalPlanNode input: final_plans=%d debate_history=%d",
        len(state["final_plans"]),
        len(state["debate_history"]),
    )
    if analysis_mode == "targeted":
        market_priorities, weekly_plan = _build_targeted_global_decision(state["final_plans"])
    else:
        from backend.skills.global_launch_decision import run as global_decision_run
        market_priorities, weekly_plan = await global_decision_run(
            state["final_plans"],
            state["debate_history"],
        )
    logger.info("GlobalPlanNode decision ready: market_priorities=%d", len(market_priorities))
    priority_map = {item.market: item for item in market_priorities}
    synchronized_plans: list[CountryLaunchPlan] = []
    for plan in state["final_plans"]:
        priority = priority_map.get(plan.market)
        if priority is None:
            synchronized_plans.append(plan)
            continue
        synchronized_plans.append(
            plan.model_copy(
                update={
                    "launch_priority": priority.launch_priority,
                    "market_fit_score": priority.market_fit_score,
                },
                deep=True,
            )
        )
    state["final_plans"] = synchronized_plans

    all_evidence = []
    for plan in synchronized_plans:
        all_evidence.extend(plan.evidence)

    product_profile = state["product_profile"]
    global_plan = GlobalLaunchPlan(
        product_id=product_profile.product_id if product_profile else "unknown",
        product_title=product_profile.title if product_profile else "unknown",
        market_priorities=market_priorities,
        debate_history=state["debate_history"],
        weekly_execution_plan=weekly_plan,
        evidence=all_evidence,
        debate_rounds_completed=len(state["debate_history"]),
        partial_failure=bool(state.get("workflow_warnings")),
        warnings=state.get("workflow_warnings", []),
        cross_market_insights=_build_cross_market_insights(synchronized_plans, analysis_mode=analysis_mode),
    )

    if run_dir:
        final_country_plans_path = run_dir / "country_plans.json"
        final_country_plans_path.write_text(
            json.dumps([plan.model_dump() for plan in synchronized_plans], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Final country plans written to %s", final_country_plans_path)

    memory_jobs = []
    if settings.ENABLE_MEMORY_JOBS and session and product_profile is not None:
        try:
            from backend.memory.jobs import enqueue_memory_jobs
            memory_jobs = await enqueue_memory_jobs(
                product_profile=product_profile,
                country_plans=synchronized_plans,
                session=session,
                platform=state["raw_input"].platform,
                run_dir=run_dir,
            )
        except Exception as exc:
            logger.warning("Memory jobs enqueue failed: %s", exc)
    global_plan.memory_jobs = memory_jobs
    logger.info("GlobalPlanNode completed: memory_jobs=%d", len(memory_jobs))
    await append_workflow_event(
        session,
        run_id=state.get("run_id", ""),
        step_name="global_plan_node",
        status="completed",
        message="全局计划生成完成",
        payload={
            "market_count": len(market_priorities),
            "partial_failure": global_plan.partial_failure,
            "memory_job_count": len(memory_jobs),
        },
    )
    await update_workflow_run_summary(
        session,
        run_id=state.get("run_id", ""),
        summary={
            "analysis_mode": analysis_mode,
            "target_market_count": len(_resolve_target_markets(state["raw_input"])),
            "completed_market_count": len(synchronized_plans),
            "fallback_market_count": len(state.get("workflow_warnings", [])),
            "completed_markets": [plan.market for plan in synchronized_plans],
            "debate_rounds_completed": len(state["debate_history"]),
            "partial_failure": global_plan.partial_failure,
            "memory_job_count": len(memory_jobs),
        },
    )

    return {"global_plan": global_plan, "memory_jobs": memory_jobs}


def _route_debate(state: WorkflowState) -> str:
    if _resolve_analysis_mode(state["raw_input"]) == "targeted":
        return "skip_debate_node"
    return "debate_node" if state.get("enable_debate", True) else "skip_debate_node"


def _resolve_target_markets(product_input: ProductInput) -> list[str]:
    cleaned = [item.strip() for item in product_input.target_markets if item and item.strip()]
    return cleaned or DEFAULT_TARGET_MARKETS


def _build_targeted_global_decision(plans: list[CountryLaunchPlan]):
    from backend.schemas.global_plan import MarketPriority, WeeklyExecutionPlan, WeeklyTask

    market_priorities = [
        MarketPriority(
            market=plan.market,
            priority_rank=index,
            launch_priority=plan.launch_priority,
            market_fit_score=plan.market_fit_score,
            rationale="定向模式下按你的目标国家直接输出落地建议，不进行跨市场优先级辩论。",
            key_risks=[risk.description for risk in plan.cultural_risks[:2]] or ["需要结合本地投放环境进一步校验。"],
            quick_wins=plan.required_asset_changes[:2] or plan.top_selling_points[:2],
        )
        for index, plan in enumerate(plans, start=1)
    ]

    tasks: list[WeeklyTask] = []
    for index, plan in enumerate(plans[:4], start=1):
        tasks.append(
            WeeklyTask(
                day=f"Week {index}",
                tasks=[
                    f"完成 {plan.market} 市场的标题、卖点和关键词落地。",
                    f"根据 {plan.market} 方案准备素材与短视频脚本。",
                ],
            )
        )
    if not tasks:
        tasks.append(WeeklyTask(day="Week 1", tasks=["补充商品信息后重新生成定向方案。"]))

    weekly_plan = WeeklyExecutionPlan(
        focus_markets=[plan.market for plan in plans],
        tasks=tasks,
        deferred_markets=[],
        deferred_reason="定向模式仅覆盖你已选择的目标国家。",
    )
    return market_priorities, weekly_plan


def _build_cross_market_insights(plans: list[CountryLaunchPlan], *, analysis_mode: str) -> list[str]:
    if analysis_mode == "targeted":
        return ["当前结果为定向模式，只覆盖你选择的目标国家，不进行五国探索式排序。"]
    if not plans:
        return []
    return [
        "优先级已综合市场契合度、文化风险与执行成本进行裁决。",
        "如需直接落地单一国家，可在上传时明确选择目标国家，系统将跳过多国排序。",
    ]


def build_graph():
    return compile_workflow_graph(checkpointer=None)


def compile_workflow_graph(*, checkpointer=None):
    graph = StateGraph(WorkflowState)
    graph.add_node("product_node", product_node)
    graph.add_node("country_experts_node", country_experts_node)
    graph.add_node("debate_node", debate_node)
    graph.add_node("skip_debate_node", skip_debate_node)
    graph.add_node("global_plan_node", global_plan_node)
    graph.set_entry_point("product_node")
    graph.add_edge("product_node", "country_experts_node")
    graph.add_conditional_edges("country_experts_node", _route_debate, {
        "debate_node": "debate_node",
        "skip_debate_node": "skip_debate_node",
    })
    graph.add_edge("debate_node", "global_plan_node")
    graph.add_edge("skip_debate_node", "global_plan_node")
    graph.add_edge("global_plan_node", END)
    return graph.compile(
        checkpointer=checkpointer,
        interrupt_after=WORKFLOW_INTERRUPT_AFTER if checkpointer is not None else None,
    )


def build_workflow_config(run_id: str) -> RunnableConfig:
    return {
        "configurable": {
            "thread_id": run_id,
        }
    }


def build_initial_workflow_state(
    *,
    product_input: ProductInput,
    enable_debate: bool,
    run_dir: Optional[Path],
    run_id: str,
) -> WorkflowState:
    return {
        "raw_input": product_input,
        "product_profile": None,
        "product_id": None,
        "country_plans": [],
        "debate_history": [],
        "final_plans": [],
        "global_plan": None,
        "memory_jobs": [],
        "enable_debate": enable_debate,
        "run_dir": str(run_dir) if run_dir else "",
        "run_id": run_id,
        "workflow_warnings": [],
    }


async def execute_workflow_graph(
    *,
    graph,
    initial_state: WorkflowState,
    config: RunnableConfig | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    resumed = False
    if config is None:
        return await graph.ainvoke(initial_state)

    has_checkpoint = await graph.checkpointer.aget_tuple(config) is not None
    invocation_input = None
    if not has_checkpoint:
        invocation_input = initial_state
    elif resume:
        resumed = True

    if invocation_input is not None or has_checkpoint:
        await graph.ainvoke(invocation_input, config=config)

    while True:
        snapshot = await graph.aget_state(config)
        if not snapshot.next:
            return {
                "values": snapshot.values,
                "resumed": resumed,
                "next_nodes": [],
            }
        resumed = True
        await graph.ainvoke(None, config=config)


async def run_workflow(
    product_input: ProductInput,
    session: Optional[AsyncSession] = None,
    chroma_client=None,
    enable_debate: bool = True,
    run_dir: Optional[Path] = None,
    run_id: str = "",
    checkpointer=None,
    resume: bool = False,
) -> GlobalLaunchPlan:
    started_at = time.monotonic()
    if session:
        await load_seeds(session)

    graph = compile_workflow_graph(checkpointer=checkpointer)
    initial_state = build_initial_workflow_state(
        product_input=product_input,
        enable_debate=enable_debate,
        run_dir=run_dir,
        run_id=run_id,
    )
    config = build_workflow_config(run_id) if run_id and checkpointer is not None else None
    register_workflow_runtime(
        run_id=run_id,
        session=session,
        chroma_client=chroma_client,
        run_dir=run_dir,
    )
    try:
        execution = await execute_workflow_graph(
            graph=graph,
            initial_state=initial_state,
            config=config,
            resume=resume,
        )
    finally:
        clear_workflow_runtime(run_id)
    final_state = execution["values"]
    global_plan: GlobalLaunchPlan = final_state["global_plan"]
    global_plan.total_workflow_seconds = round(time.monotonic() - started_at, 2)
    global_plan.debate_rounds_completed = len(global_plan.debate_history)
    return global_plan
