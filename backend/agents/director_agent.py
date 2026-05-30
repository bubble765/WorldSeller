"""
DirectorAgent: orchestrates structured debate between country experts.
Produces debate history for the final global launch decision.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import DebateRound
from backend.utils.llm_client import get_instructor_client, call_with_retry

logger = logging.getLogger(__name__)

MAX_DEBATE_ROUNDS = 2


class DirectorQuestion(BaseModel):
    question: str = Field(description="针对各国专家建议的尖锐追问，中文输出")
    focus_markets: list[str] = Field(description="此问题主要针对的市场")


class CountryResponse(BaseModel):
    market: str
    original_recommendation: str = Field(description="中文，辩论前建议")
    revised_recommendation: str = Field(description="中文，辩论后建议")
    revision_reason: str = Field(description="中文，说明为什么修改或维持")
    was_revised: bool = Field(description="是否修正了原建议")
    revised_launch_priority: str | None = Field(
        default=None,
        description="若修正优先级，必须为 High / Medium / Low 之一"
    )
    revised_market_fit_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="若修正市场契合度，填写 0-100 整数"
    )
    revised_primary_positioning: str | None = Field(
        default=None,
        description="若修正核心定位，填写中文新定位"
    )
    revised_required_asset_changes: list[str] | None = Field(
        default=None,
        description="若修正素材动作，填写 1-3 条中文"
    )
    revised_product_adjustment_suggestions: list[str] | None = Field(
        default=None,
        description="若修正产品调整建议，填写 1-3 条中文"
    )


class DebateRoundOutput(BaseModel):
    director_question: str
    country_responses: list[CountryResponse]
    consensus_reached: bool = Field(description="Whether markets reached consensus on priorities")


async def run_debate(
    plans: list[CountryLaunchPlan],
    session: Optional[AsyncSession] = None,
) -> tuple[list[CountryLaunchPlan], list[DebateRound]]:
    """
    Run up to MAX_DEBATE_ROUNDS of director-led debate between country experts.
    Returns updated country plans plus debate history.
    """
    client, cfg = get_instructor_client("director")
    debate_history: list[DebateRound] = []
    working_plans = [plan.model_copy(deep=True) for plan in plans]

    # Initial market summaries for debate context
    market_summaries = _build_market_summaries(working_plans)

    for round_num in range(1, MAX_DEBATE_ROUNDS + 1):
        logger.info("Debate round %d/%d starting.", round_num, MAX_DEBATE_ROUNDS)

        # Director generates challenging question
        question_prompt = _build_director_question_prompt(
            market_summaries, debate_history, round_num
        )
        question_output = await call_with_retry(
            client,
            DirectorQuestion,
            [{"role": "user", "content": question_prompt}],
            **cfg,
        )

        # Each country expert responds in parallel
        async def get_response(plan: CountryLaunchPlan) -> CountryResponse:
            response_prompt = _build_country_response_prompt(
                plan, question_output.question, debate_history
            )
            response_output = await call_with_retry(
                client,
                CountryResponse,
                [{"role": "user", "content": response_prompt}],
                **cfg,
            )
            response_output.market = plan.market
            return response_output

        responses: list[CountryResponse] = await asyncio.gather(
            *[get_response(plan) for plan in working_plans]
        )

        # Check consensus
        consensus_prompt = _build_consensus_check_prompt(responses, round_num)
        class ConsensusCheck(BaseModel):
            consensus_reached: bool
            reason: str

        consensus_check = await call_with_retry(
            client,
            ConsensusCheck,
            [{"role": "user", "content": consensus_prompt}],
            **cfg,
        )

        round_result = DebateRound(
            round_num=round_num,
            director_question=question_output.question,
            country_responses=[
                {
                    "market": r.market,
                    "original_recommendation": r.original_recommendation,
                    "revised_recommendation": r.revised_recommendation,
                    "revision_reason": r.revision_reason,
                    "was_revised": r.was_revised,
                    "revised_launch_priority": r.revised_launch_priority,
                    "revised_market_fit_score": r.revised_market_fit_score,
                    "revised_primary_positioning": r.revised_primary_positioning,
                    "revised_required_asset_changes": r.revised_required_asset_changes,
                    "revised_product_adjustment_suggestions": r.revised_product_adjustment_suggestions,
                }
                for r in responses
            ],
            consensus_reached=getattr(consensus_check, "consensus_reached", False),
            round_summary=getattr(consensus_check, "reason", ""),
        )
        debate_history.append(round_result)
        working_plans = _apply_debate_updates(working_plans, responses, round_num)
        market_summaries = _build_market_summaries(working_plans)

        if round_result.consensus_reached:
            logger.info("Consensus reached at round %d.", round_num)
            break

    return working_plans, debate_history


def _apply_debate_updates(
    plans: list[CountryLaunchPlan],
    responses: list[CountryResponse],
    round_num: int,
) -> list[CountryLaunchPlan]:
    response_map = {resp.market: resp for resp in responses}
    updated_plans: list[CountryLaunchPlan] = []

    for plan in plans:
        response = response_map.get(plan.market)
        if response is None or not response.was_revised:
            updated_plans.append(plan)
            continue

        update_payload = {"debate_round_added_at": round_num}
        if response.revised_launch_priority in {"High", "Medium", "Low"}:
            update_payload["launch_priority"] = response.revised_launch_priority
        if response.revised_market_fit_score is not None:
            update_payload["market_fit_score"] = response.revised_market_fit_score
        if response.revised_primary_positioning:
            update_payload["primary_positioning"] = response.revised_primary_positioning
        if response.revised_required_asset_changes:
            update_payload["required_asset_changes"] = response.revised_required_asset_changes
        if response.revised_product_adjustment_suggestions:
            update_payload["product_adjustment_suggestions"] = response.revised_product_adjustment_suggestions

        updated_plans.append(plan.model_copy(update=update_payload, deep=True))

    return updated_plans


def _build_market_summaries(plans: list[CountryLaunchPlan]) -> str:
    lines = ["## Market Analysis Summaries\n"]
    for plan in plans:
        lines.append(
            f"**{plan.market}**: fit={plan.market_fit_score}, priority={plan.launch_priority}\n"
            f"  Positioning: {plan.primary_positioning}\n"
            f"  Top risks: {'; '.join(r.description for r in plan.cultural_risks[:2])}\n"
        )
    return "\n".join(lines)


def _build_director_question_prompt(
    summaries: str,
    history: list[DebateRound],
    round_num: int,
) -> str:
    history_text = ""
    if history:
        history_text = "\n\nPrevious rounds:\n" + "\n".join(
            f"Round {r.round_num}: {r.director_question}" for r in history
        )

    return f"""你是全球上市总监，负责主持多市场进入辩论。请用中文输出所有文本字段。
请审阅以下各国专家的建议，为第 {round_num} 轮辩论生成一个追问。

{summaries}{history_text}

你的追问应当：
- 挑战假设或资源分配冲突
- 迫使专家在竞争市场之间证明优先级
- 聚焦 ROI、文化契合度或风险管理
- 具体且可执行

第 {round_num} 轮重点：{"初始优先级排序" if round_num == 1 else "资源冲突与取舍" if round_num == 2 else "风险缓解策略" if round_num == 3 else "最终共识"}"""


def _build_country_response_prompt(
    plan: CountryLaunchPlan,
    question: str,
    history: list[DebateRound],
) -> str:
    return f"""你是 {plan.market} 国家专家，负责当前商品的本地市场进入建议。请用中文输出。

你当前的建议：
- 市场契合度评分：{plan.market_fit_score}
- 上线优先级：{plan.launch_priority}
- 核心定位：{plan.primary_positioning}
- 主要风险：{'; '.join(r.description for r in plan.cultural_risks[:2])}

总监的追问：{question}

请作为 {plan.market} 专家回应：
1. 清晰陈述你的原始建议
2. 若总监追问揭示了有效的顾虑，则修正建议
3. 说明你的理由

补充要求：
- was_revised：若你修改了原建议，填 true；否则填 false。
- revised_launch_priority：只有在调整优先级时填写 High / Medium / Low。
- revised_market_fit_score：只有在调整评分时填写 0-100 整数。
- revised_primary_positioning：只有在调整定位时填写。
- revised_required_asset_changes：只有在调整素材动作时填写。
- revised_product_adjustment_suggestions：只有在调整产品动作时填写。
- 所有说明必须用中文。

请结合 {plan.market} 的具体市场条件作答。"""


def _build_consensus_check_prompt(responses: list[CountryResponse], round_num: int) -> str:
    response_text = "\n".join(
        f"{r.market}: {r.revised_recommendation}" for r in responses
    )
    return f"""请审阅以下第 {round_num} 轮辩论中各国专家的回应。

{response_text}

判断各方对上线优先级是否已达成共识，考量：
- 优先级是否已清晰分层（高/中/低）？
- 资源冲突是否已解决？
- 各方对哪个市场先上线是否有一致意见？

输出 consensus_reached（true/false）和 reason（中文）。"""
