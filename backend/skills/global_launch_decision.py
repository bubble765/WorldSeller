"""
GlobalLaunchDecisionSkill: takes all CountryLaunchPlans + debate history
→ produces ranked MarketPriority list + WeeklyExecutionPlan.
"""
from __future__ import annotations

import logging
from pydantic import BaseModel, Field

from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import MarketPriority, DebateRound, WeeklyExecutionPlan, WeeklyTask
from backend.utils.llm_client import get_instructor_client, call_with_retry

logger = logging.getLogger(__name__)


class WeeklyPlanOutput(BaseModel):
    week_1: str = Field(description="第一周重点：最高优先级市场的启动行动（中文）")
    week_2: str = Field(description="第二周重点：第二优先市场 + 内容本地化（中文）")
    week_3: str = Field(description="第三周重点：第三市场 + 阶段性复盘（中文）")
    week_4: str = Field(description="第四周重点：剩余市场 + 整体优化（中文）")


class GlobalDecisionOutput(BaseModel):
    market_priorities: list[MarketPriority] = Field(
        description="All markets ranked by launch priority, highest first"
    )
    weekly_execution_plan: WeeklyPlanOutput = Field(
        description="4-week execution roadmap"
    )
    global_rationale: str = Field(
        description="2-3 sentences explaining the overall prioritization logic"
    )


def _normalize_market_priorities(priorities: list[MarketPriority]) -> list[MarketPriority]:
    sorted_items = sorted(
        priorities,
        key=lambda item: (-item.market_fit_score, item.market),
    )
    normalized: list[MarketPriority] = []
    for index, item in enumerate(sorted_items, start=1):
        normalized.append(item.model_copy(update={"priority_rank": index}, deep=True))
    return normalized


def _build_deferred_reason(
    *,
    focus_markets: list[str],
    deferred_markets: list[str],
    global_rationale: str,
) -> str:
    if not deferred_markets:
        return ""
    focus_text = "、".join(focus_markets) if focus_markets else "当前优先市场"
    deferred_text = "、".join(deferred_markets)
    rationale = (global_rationale or "").strip()
    prefix = f"当前先集中资源推进 {focus_text}，{deferred_text} 进入暂缓队列，待前两市场验证完成后再跟进。"
    if not rationale:
        return prefix
    return f"{prefix} {rationale}"


async def run(
    plans: list[CountryLaunchPlan],
    debate_history: list[DebateRound],
) -> tuple[list[MarketPriority], dict]:
    """
    Synthesize all country plans + debate rounds into final global launch decision.
    Returns (market_priorities, weekly_execution_plan_dict).
    """
    client, cfg = get_instructor_client("director")

    plans_summary = "\n".join(
        f"- {p.market}: fit_score={p.market_fit_score}, priority={p.launch_priority}, "
        f"positioning={p.primary_positioning}, risks={len(p.cultural_risks)}"
        for p in plans
    )

    debate_summary = ""
    if debate_history:
        rounds_text = []
        for r in debate_history:
            rounds_text.append(
                f"Round {r.round_num}: {r.director_question} "
                f"(consensus={'yes' if r.consensus_reached else 'no'})"
            )
        debate_summary = "\nDebate rounds:\n" + "\n".join(rounds_text)

    prompt = f"""你是全球上市总监，正在做最终的市场进入决策。请用中文输出所有文本字段。

各市场分析结果：
{plans_summary}
{debate_summary}

根据各市场已有分析、风险情况、资源投入和辩论结论，输出：
1. market_priorities：对全部 {len(plans)} 个市场排名。每个市场填写：priority_rank（1=最高）、launch_priority（High/Medium/Low）、market_fit_score（0-100）、rationale（中文，为什么是这个排名）、key_risks（中文列表）、quick_wins（中文列表，可立即执行的动作）。
2. weekly_execution_plan：4周上线路线图，用中文描述每周重点。
3. global_rationale：2-3句总结整体优先级逻辑（中文）。

硬性要求：
- 最终排序必须自洽，priority_rank 不得重复。
- 这里的 market_fit_score 不再表示“单纯市场契合度”，而是最终综合分：必须同时考虑需求匹配、文化风险、合规复杂度、执行成本、进入时机和辩论结论。
- priority_rank 必须严格按 market_fit_score 从高到低排列；如果两个市场分数相同，再在 rationale 中解释取舍。
- weekly_execution_plan 的 week_1 和 week_2 只能围绕最终前两名市场展开，不要把第3名及之后的市场写成“重点推进市场”。
- 第3名及之后的市场只能写成“预研 / 认证准备 / 素材储备 / 延后进入”，不能与前两名并列。
- global_rationale 只解释排序逻辑，不要额外引入与最终排序矛盾的新市场结论。

每个字段保持简洁。优先选择契合度高、风险可控的市场。"""

    output = await call_with_retry(
        client,
        GlobalDecisionOutput,
        [{"role": "user", "content": prompt}],
        **cfg,
    )

    normalized_priorities = _normalize_market_priorities(output.market_priorities)
    focus_markets = [p.market for p in normalized_priorities[:2]]
    deferred_markets = [p.market for p in normalized_priorities[2:]]

    week_1_text = output.weekly_execution_plan.week_1.strip()
    week_2_text = output.weekly_execution_plan.week_2.strip()
    week_3_text = output.weekly_execution_plan.week_3.strip()
    week_4_text = output.weekly_execution_plan.week_4.strip()

    weekly_plan = WeeklyExecutionPlan(
        focus_markets=focus_markets,
        tasks=[
            WeeklyTask(day="Week 1", tasks=[f"优先推进 {focus_markets[0]}：{week_1_text}" if focus_markets else week_1_text]),
            WeeklyTask(day="Week 2", tasks=[f"重点承接 {focus_markets[1]}：{week_2_text}" if len(focus_markets) > 1 else week_2_text]),
            WeeklyTask(day="Week 3", tasks=[f"继续优化 {focus_markets[0]} 与 {focus_markets[1]} 的上线动作，并对暂缓市场做预研储备：{week_3_text}" if len(focus_markets) > 1 else week_3_text]),
            WeeklyTask(day="Week 4", tasks=[f"复盘 {focus_markets[0]}、{focus_markets[1]} 的投放与转化表现，同时只为暂缓市场准备后续进入条件：{week_4_text}" if len(focus_markets) > 1 else week_4_text]),
        ],
        deferred_markets=deferred_markets,
        deferred_reason=_build_deferred_reason(
            focus_markets=focus_markets,
            deferred_markets=deferred_markets,
            global_rationale=output.global_rationale,
        ),
    )

    return normalized_priorities, weekly_plan
