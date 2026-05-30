from __future__ import annotations

import json
import shutil
from pathlib import Path

from sqlalchemy import select

from backend.db.models import (
    CountryExpertSummary,
    CountryMemoryConflict,
    CountryPatternMemory,
    CountryProceduralMemory,
)
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import GlobalLaunchPlan


def read_json_if_exists(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_json_dir(dir_path: Path) -> list[dict]:
    if not dir_path.exists():
        return []
    items: list[dict] = []
    for path in sorted(dir_path.glob("*.json")):
        payload = read_json_if_exists(path, {})
        if payload:
            items.append(payload)
    return items


def read_run_artifacts(run_dir: str | Path) -> dict:
    run_path = Path(run_dir)
    return {
        "run_dir": str(run_path.resolve()),
        "global_plan": read_json_if_exists(run_path / "global_plan.json", None),
        "country_plans": read_json_if_exists(run_path / "country_plans.json", []),
        "memory_jobs_status": read_json_if_exists(run_path / "memory_jobs_status.json", []),
        "memory_market_snapshots": read_json_if_exists(run_path / "memory_market_snapshots.json", []),
        "memory_contexts": read_json_dir(run_path / "memory_contexts"),
        "web_research": read_json_dir(run_path / "web_research"),
        "run_failure": read_json_if_exists(run_path / "run_failure.json", None),
        "stdout_log": (run_path / "stdout.log").read_text(encoding="utf-8") if (run_path / "stdout.log").exists() else "",
        "stderr_log": (run_path / "stderr.log").read_text(encoding="utf-8") if (run_path / "stderr.log").exists() else "",
        "report_md": (run_path / "report.md").read_text(encoding="utf-8") if (run_path / "report.md").exists() else "",
        "debate_details_md": (run_path / "debate_details.md").read_text(encoding="utf-8") if (run_path / "debate_details.md").exists() else "",
    }


def clear_run_artifacts(run_dir: str | Path, *, keep_logs: bool = False) -> None:
    run_path = Path(run_dir)
    if not run_path.exists():
        return

    removable_files = [
        "global_plan.json",
        "country_plans.json",
        "country_plan_failures.json",
        "memory_jobs_status.json",
        "memory_market_snapshots.json",
        "run_failure.json",
        "report.md",
        "debate_details.md",
        "langgraph_checkpoint.pkl",
        "langgraph_checkpoint.pkl.tmp",
    ]
    if not keep_logs:
        removable_files.extend(["stdout.log", "stderr.log"])

    for filename in removable_files:
        path = run_path / filename
        if path.exists():
            path.unlink()

    for dirname in ["memory_contexts", "web_research"]:
        path = run_path / dirname
        if path.exists():
            shutil.rmtree(path)


async def build_memory_market_snapshots(country_plans: list[CountryLaunchPlan], session) -> list[dict]:
    snapshots: list[dict] = []
    for plan in country_plans:
        market = plan.market
        summary_row = (
            await session.execute(
                select(CountryExpertSummary).where(CountryExpertSummary.market == market).limit(1)
            )
        ).scalar_one_or_none()
        procedural_rows = (
            await session.execute(
                select(CountryProceduralMemory).where(
                    CountryProceduralMemory.market == market
                ).order_by(CountryProceduralMemory.last_updated.desc()).limit(3)
            )
        ).scalars().all()
        pattern_rows = (
            await session.execute(
                select(CountryPatternMemory).where(
                    CountryPatternMemory.market == market
                ).order_by(
                    CountryPatternMemory.freshness_score.desc(),
                    CountryPatternMemory.support_count.desc(),
                    CountryPatternMemory.contradiction_count.asc(),
                ).limit(5)
            )
        ).scalars().all()
        conflict_rows = (
            await session.execute(
                select(CountryMemoryConflict).where(
                    CountryMemoryConflict.market == market,
                    CountryMemoryConflict.status == "open",
                ).order_by(CountryMemoryConflict.created_at.desc()).limit(5)
            )
        ).scalars().all()

        snapshots.append(
            {
                "market": market,
                "summary": {
                    "analysis_count": summary_row.analysis_count if summary_row else 0,
                    "top_patterns": json.loads(summary_row.top_patterns or "[]") if summary_row else [],
                    "risk_summary": summary_row.risk_summary if summary_row else "",
                    "procedural_hint_text": summary_row.procedural_hint_text if summary_row else "",
                    "category_patterns": json.loads(summary_row.category_patterns or "{}") if summary_row else {},
                    "scoped_summaries": json.loads(summary_row.scoped_summaries or "{}") if summary_row else {},
                },
                "procedural_layers": [
                    {
                        "category": row.category,
                        "subcategory": row.subcategory,
                        "checklist": json.loads(row.checklist_json or "[]"),
                        "preferred_reasoning_order": json.loads(row.preferred_reasoning_order or "[]"),
                        "high_risk_triggers": json.loads(row.high_risk_triggers or "[]"),
                        "last_updated": row.last_updated.isoformat() if row.last_updated else None,
                    }
                    for row in procedural_rows
                ],
                "top_patterns": [
                    {
                        "pattern_id": row.id,
                        "pattern_type": row.pattern_type,
                        "category": row.category,
                        "subcategory": row.subcategory,
                        "scope_key": row.scope_key,
                        "statement": row.statement,
                        "support_count": row.support_count,
                        "contradiction_count": row.contradiction_count,
                        "freshness_score": row.freshness_score,
                        "confidence": row.confidence,
                    }
                    for row in pattern_rows
                ],
                "open_conflicts": [
                    {
                        "conflict_id": row.id,
                        "pattern_id": row.pattern_id,
                        "conflict_reason": row.conflict_reason,
                        "conflicting_episode_ids": json.loads(row.conflicting_episode_ids or "[]"),
                        "created_at": row.created_at.isoformat() if row.created_at else None,
                    }
                    for row in conflict_rows
                ],
            }
        )
    return snapshots


def write_report(global_plan: GlobalLaunchPlan, country_plans: list[CountryLaunchPlan], path: Path, enable_debate: bool, memory_snapshot: list[dict] | None = None) -> None:
    memory_snapshot = memory_snapshot or []
    priority_order = {mp.market: mp.priority_rank for mp in global_plan.market_priorities}
    sorted_plans = sorted(country_plans, key=lambda p: priority_order.get(p.market, 99))

    debate_tag = "（含多智能体辩论）" if enable_debate else "（无辩论版）"
    lines = [
        f"# WorldSeller 全球上市分析报告 {debate_tag}",
        "",
        f"**商品**：{global_plan.product_title}",
        "",
        "---",
        "",
        "## 一、市场优先级总览",
        "",
    ]
    priority_cn = {"High": "高", "Medium": "中", "Low": "低"}
    for mp in global_plan.market_priorities:
        lines.append(
            f"| 第{mp.priority_rank}优先级 | **{mp.market}** | 综合分 {mp.market_fit_score}/100 | {priority_cn.get(mp.launch_priority, mp.launch_priority)}优先级 |"
        )
    lines += ["", "> 注：综合分已同时考虑需求匹配、风险、资源投入与进入时机；优先级排名直接按综合分排序。", "", "---", "", "## 二、各国摘要", ""]

    for cp in sorted_plans:
        rank = priority_order.get(cp.market, "-")
        lines += [f"## {cp.market}（第{rank}优先级 · 综合分 {cp.market_fit_score}/100）", ""]
        if getattr(cp, "generation_status", "complete") == "fallback":
            lines.append("- **生成状态**：降级方案（需人工复核）")
        if getattr(cp, "generation_warnings", None):
            for warning in cp.generation_warnings[:2]:
                lines.append(f"- **警告**：{warning}")
        lines.append(f"- **定位方向**：{cp.primary_positioning}")
        lines.append(f"- **目标客群**：{cp.target_customer}")
        if cp.top_selling_points:
            lines.append("- **核心卖点**：")
            for sp in cp.top_selling_points[:3]:
                lines.append(f"  - {sp}")
        if cp.localized_market_assets:
            lines.append(f"- **目标语标题（{cp.localized_market_assets.target_language}）**：{cp.localized_market_assets.listing_title_local}")
        if cp.cultural_risks:
            lines.append("- **关键风险**：")
            for risk in cp.cultural_risks[:3]:
                sev = str(getattr(risk, "severity", getattr(risk, "level", "medium"))).lower()
                level_cn = {"high": "🔴 高", "medium": "🟡 中", "low": "🟢 低"}.get(sev, sev)
                lines.append(f"  - [{level_cn}] {risk.description}")
        if cp.required_asset_changes:
            lines.append("- **优先素材动作**：")
            for item in cp.required_asset_changes[:3]:
                lines.append(f"  - {item}")
        lines += ["", "---", ""]

    lines += ["## 三、四周执行计划", ""]
    if global_plan.weekly_execution_plan:
        wep = global_plan.weekly_execution_plan
        lines.append(f"**重点推进市场**：{', '.join(wep.focus_markets)}")
        lines.append("")
        for task in wep.tasks:
            lines.append(f"**{task.day}**")
            for t in task.tasks:
                lines.append(f"  - {t}")
            lines.append("")
        if wep.deferred_markets:
            lines.append(f"**暂缓市场**：{', '.join(wep.deferred_markets)}")
            lines.append(f"*暂缓原因：{wep.deferred_reason}*")
            lines.append("")
    lines += ["---", ""]

    if enable_debate and global_plan.debate_history:
        lines += ["## 四、辩论说明", "", "- 详细辩论记录、各国专家回应与修正点已拆分到 `debate_details.md`。", ""]

    if global_plan.warnings:
        lines += ["## 五、运行警告", ""]
        for warning in global_plan.warnings:
            market_prefix = f"{warning.market}: " if warning.market else ""
            lines.append(f"- [{warning.code}] {market_prefix}{warning.message}")
        lines.append("")

    if global_plan.memory_jobs:
        lines += ["## 六、Memory Jobs", ""]
        for job in global_plan.memory_jobs:
            detail_path = job.decision_summary.get("detail_path", "") if job.decision_summary else ""
            line = f"- {job.market}: {job.status}（{job.job_id}，attempt {job.attempt_count}/{job.max_attempts}）"
            if detail_path:
                line += f" -> {detail_path}"
            lines.append(line)
        lines.append("")

    learned_markets = [item for item in memory_snapshot if item.get("summary", {}).get("analysis_count", 0) > 0]
    if learned_markets:
        lines += ["## 七、已沉淀的国家经验", ""]
        for item in learned_markets:
            summary = item.get("summary", {})
            top_patterns = summary.get("top_patterns", [])
            procedural_hint_text = summary.get("procedural_hint_text", "")
            open_conflicts = item.get("open_conflicts", [])
            lines.append(f"### {item['market']}（analysis_count={summary.get('analysis_count', 0)}）")
            if top_patterns:
                lines.append(f"- Top pattern: {top_patterns[0]}")
            if procedural_hint_text:
                lines.append(f"- Procedural: {procedural_hint_text}")
            if open_conflicts:
                lines.append(f"- Open conflicts: {len(open_conflicts)}")
            lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def write_debate_details(global_plan: GlobalLaunchPlan, path: Path) -> None:
    lines = ["# WorldSeller 辩论明细", "", f"**商品**：{global_plan.product_title}", ""]
    for rd in global_plan.debate_history:
        consensus = "已达成共识 ✓" if rd.consensus_reached else "未达成共识"
        lines.append(f"## 第 {rd.round_num} 轮（{consensus}）")
        lines.append("")
        lines.append(f"**总监追问**：{rd.director_question}")
        lines.append("")
        if rd.round_summary:
            lines.append(f"**本轮共识判断**：{rd.round_summary}")
            lines.append("")
        for resp in rd.country_responses:
            lines.append(f"### {resp.market} 专家回应")
            lines.append(f"- 原始建议：{resp.original_recommendation}")
            lines.append(f"- 修正后建议：{resp.revised_recommendation}")
            lines.append(f"- 是否修正：{'是' if resp.was_revised else '否'}")
            if resp.revised_launch_priority:
                lines.append(f"- 新优先级：{resp.revised_launch_priority}")
            if resp.revised_market_fit_score is not None:
                lines.append(f"- 新契合度评分：{resp.revised_market_fit_score}")
            lines.append(f"- 修正原因：{resp.revision_reason}")
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
