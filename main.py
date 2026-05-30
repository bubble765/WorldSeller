"""
WorldSeller CLI entry point.
Usage:
  python main.py data/products/demo_sun_cardigan.json
  python main.py data/products/demo_sun_cardigan.json --no-debate
"""
from __future__ import annotations

import asyncio
import argparse
import json
import logging
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


def _read_database_url_from_env_file() -> str | None:
    env_path = Path(".env")
    if not env_path.exists():
        return None
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "DATABASE_URL":
            return value.strip()
    return None


def _sqlite_path_from_database_url(database_url: str) -> Path | None:
    prefix = "sqlite+aiosqlite:///"
    if not database_url.startswith(prefix):
        return None
    return Path(database_url[len(prefix):])


def _ensure_writable_database_url() -> str:
    database_url = (
        os.environ.get("DATABASE_URL")
        or _read_database_url_from_env_file()
        or "sqlite+aiosqlite:///./worldseller.db"
    )
    sqlite_path = _sqlite_path_from_database_url(database_url)
    if sqlite_path is None:
        os.environ["DATABASE_URL"] = database_url
        return database_url

    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        connection = sqlite3.connect(sqlite_path, timeout=1)
        connection.execute("PRAGMA busy_timeout=1000;")
        connection.execute("BEGIN IMMEDIATE;")
        connection.rollback()
        connection.close()
        os.environ["DATABASE_URL"] = database_url
        return database_url
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        fallback_path = sqlite_path.with_name(f"{sqlite_path.stem}_autorun{sqlite_path.suffix}")
        fallback_url = f"sqlite+aiosqlite:///{fallback_path.as_posix()}"
        logger.warning("Primary SQLite DB is locked; falling back to %s", fallback_path)
        os.environ["DATABASE_URL"] = fallback_url
        return fallback_url


async def run(product_json_path: str, enable_debate: bool) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db, AsyncSessionLocal
    from backend.knowledge.chroma_service import init_chroma, index_knowledge_base
    from backend.memory.seed_loader import load_seeds
    from backend.schemas.country import CountryLaunchPlan
    from backend.workflow.graph import run_workflow
    from backend.schemas.product import ProductInput

    # 1. Init DB
    logger.info("Initialising database … (%s)", effective_database_url)
    await init_db()

    # 2. Init ChromaDB + index knowledge base
    logger.info("Initialising ChromaDB …")
    chroma_client = await init_chroma()
    await index_knowledge_base(chroma_client)

    # 3. Load seed memory (idempotent)
    logger.info("Loading seed memory …")
    async with AsyncSessionLocal() as session:
        await load_seeds(session)

    # 4. Load product
    product_data = json.loads(Path(product_json_path).read_text(encoding="utf-8"))
    product_input = ProductInput(**product_data)
    logger.info("Product loaded: %s", product_input.title)

    # 5. Create run directory: output/run_YYYYMMDD_HHMMSS/
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    mode = "with_debate" if enable_debate else "no_debate"
    run_dir = Path("output") / f"run_{timestamp}_{mode}"
    run_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Run directory: %s", run_dir)

    # 6. Run workflow
    async with AsyncSessionLocal() as session:
        global_plan = await run_workflow(
            product_input,
            session,
            chroma_client,
            enable_debate=enable_debate,
            run_dir=run_dir,
            run_id="",
        )

    # 7. Save full plan as JSON
    plan_json_path = run_dir / "global_plan.json"
    plan_json_path.write_text(
        json.dumps(global_plan.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 8. Write Markdown report
    country_plans = [
        CountryLaunchPlan(**item)
        for item in json.loads((run_dir / "country_plans.json").read_text(encoding="utf-8"))
    ]
    report_path = run_dir / "report.md"
    _write_report(global_plan, country_plans, report_path, enable_debate)
    if enable_debate and global_plan.debate_history:
        debate_path = run_dir / "debate_details.md"
        _write_debate_details(global_plan, debate_path)
        logger.info("✅ Debate details written to %s", debate_path)
    logger.info("✅ Report written to %s", report_path)
    print(f"\n{'='*60}")
    print(f"Run directory : {run_dir.resolve()}")
    print(f"Report        : {report_path.resolve()}")
    print(f"Country plans : {(run_dir / 'country_plans.json').resolve()}")
    print(f"Full plan JSON: {plan_json_path.resolve()}")
    print(f"{'='*60}\n")
    print(report_path.read_text(encoding="utf-8"))


async def show_memory_job_status(
    *,
    job_id: str | None = None,
    product_id: str | None = None,
    run_dir: str | None = None,
) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db
    from backend.memory import get_memory_job_status, list_memory_jobs_by_product, list_memory_jobs_by_run_dir

    logger.info("Initialising database for memory status query … (%s)", effective_database_url)
    await init_db()

    if job_id:
        status = await get_memory_job_status(job_id)
        if status is None:
            print(json.dumps({"job_id": job_id, "found": False}, ensure_ascii=False, indent=2))
            return
        print(json.dumps(status.model_dump(), ensure_ascii=False, indent=2))
        return

    if product_id:
        statuses = await list_memory_jobs_by_product(product_id)
        print(json.dumps([item.model_dump() for item in statuses], ensure_ascii=False, indent=2))
        return

    if run_dir:
        statuses = await list_memory_jobs_by_run_dir(str(Path(run_dir)))
        print(json.dumps([item.model_dump() for item in statuses], ensure_ascii=False, indent=2))
        return


async def control_memory_job(*, job_id: str, action: str) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db
    from backend.memory import cancel_memory_job, requeue_memory_job

    logger.info("Initialising database for memory job control … (%s)", effective_database_url)
    await init_db()

    if action == "cancel":
        status = await cancel_memory_job(job_id)
    elif action == "requeue":
        status = await requeue_memory_job(job_id)
    else:
        raise ValueError(f"Unsupported action: {action}")

    if status is None:
        print(json.dumps({"job_id": job_id, "found": False, "action": action}, ensure_ascii=False, indent=2))
        return
    print(json.dumps(status.model_dump(), ensure_ascii=False, indent=2))


async def show_memory_conflicts(*, market: str | None = None, status: str | None = None) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db, AsyncSessionLocal
    from backend.memory import list_memory_conflicts

    logger.info("Initialising database for memory conflict query … (%s)", effective_database_url)
    await init_db()
    async with AsyncSessionLocal() as session:
        rows = await list_memory_conflicts(session, market=market, status=status)
        print(
            json.dumps(
                [
                    {
                        "id": row.id,
                        "market": row.market,
                        "pattern_id": row.pattern_id,
                        "conflicting_episode_ids": json.loads(row.conflicting_episode_ids or "[]"),
                        "conflict_reason": row.conflict_reason,
                        "status": row.status,
                        "created_at": row.created_at.isoformat() if row.created_at else None,
                    }
                    for row in rows
                ],
                ensure_ascii=False,
                indent=2,
            )
        )


async def control_memory_conflict(*, conflict_id: int, action: str) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db, AsyncSessionLocal
    from backend.memory import update_memory_conflict_status

    logger.info("Initialising database for memory conflict control … (%s)", effective_database_url)
    await init_db()
    status_map = {
        "resolve": "resolved",
        "ignore": "ignored",
        "reopen": "open",
    }
    target_status = status_map[action]
    async with AsyncSessionLocal() as session:
        row = await update_memory_conflict_status(
            session,
            conflict_id=conflict_id,
            new_status=target_status,
        )
        if row is None:
            print(json.dumps({"conflict_id": conflict_id, "found": False, "action": action}, ensure_ascii=False, indent=2))
            return
        print(
            json.dumps(
                {
                    "id": row.id,
                    "market": row.market,
                    "pattern_id": row.pattern_id,
                    "status": row.status,
                    "conflict_reason": row.conflict_reason,
                    "conflicting_episode_ids": json.loads(row.conflicting_episode_ids or "[]"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )


async def refresh_run_artifacts(run_dir: str) -> None:
    effective_database_url = _ensure_writable_database_url()
    from backend.db.session import init_db
    from backend.memory import list_memory_jobs_by_run_dir
    from backend.schemas.country import CountryLaunchPlan
    from backend.schemas.global_plan import GlobalLaunchPlan

    logger.info("Initialising database for run refresh … (%s)", effective_database_url)
    await init_db()

    run_path = Path(run_dir)
    global_plan_path = run_path / "global_plan.json"
    country_plans_path = run_path / "country_plans.json"
    report_path = run_path / "report.md"

    if not global_plan_path.exists():
        print(
            json.dumps(
                {
                    "run_dir": str(run_path.resolve()),
                    "refreshed": False,
                    "error": f"global_plan.json not found in {run_path}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if not country_plans_path.exists():
        print(
            json.dumps(
                {
                    "run_dir": str(run_path.resolve()),
                    "refreshed": False,
                    "error": f"country_plans.json not found in {run_path}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    global_plan = GlobalLaunchPlan(**json.loads(global_plan_path.read_text(encoding="utf-8")))
    country_plans = [
        CountryLaunchPlan(**item)
        for item in json.loads(country_plans_path.read_text(encoding="utf-8"))
    ]

    latest_jobs = await list_memory_jobs_by_run_dir(str(run_path.resolve()))
    global_plan.memory_jobs = latest_jobs
    global_plan_path.write_text(
        json.dumps(global_plan.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    memory_snapshot = await _build_memory_market_snapshots(country_plans)
    enable_debate = bool(global_plan.debate_history)
    _write_report(global_plan, country_plans, report_path, enable_debate, memory_snapshot)

    snapshot_path = run_path / "memory_jobs_status.json"
    snapshot_path.write_text(
        json.dumps([item.model_dump() for item in latest_jobs], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    memory_snapshot_path = run_path / "memory_market_snapshots.json"
    memory_snapshot_path.write_text(
        json.dumps(memory_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "run_dir": str(run_path.resolve()),
                "product_id": global_plan.product_id,
                "memory_job_count": len(latest_jobs),
                "global_plan_json": str(global_plan_path.resolve()),
                "report_md": str(report_path.resolve()),
                "memory_jobs_status_json": str(snapshot_path.resolve()),
                "memory_market_snapshots_json": str(memory_snapshot_path.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


async def _build_memory_market_snapshots(country_plans) -> list[dict]:
    from sqlalchemy import select
    from backend.db.models import (
        CountryExpertSummary,
        CountryMemoryConflict,
        CountryPatternMemory,
        CountryProceduralMemory,
    )
    from backend.db.session import AsyncSessionLocal

    snapshots: list[dict] = []
    async with AsyncSessionLocal() as session:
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


def _write_report(global_plan, country_plans, path: Path, enable_debate: bool, memory_snapshot: list[dict] | None = None) -> None:
    from backend.schemas.global_plan import GlobalLaunchPlan
    plan: GlobalLaunchPlan = global_plan
    memory_snapshot = memory_snapshot or []

    priority_order = {mp.market: mp.priority_rank for mp in plan.market_priorities}
    sorted_plans = sorted(
        country_plans,
        key=lambda p: priority_order.get(p.market, 99),
    )

    debate_tag = "（含多智能体辩论）" if enable_debate else "（无辩论版）"
    lines = [
        f"# WorldSeller 全球上市分析报告 {debate_tag}",
        "",
        f"**商品**：{plan.product_title}",
        "",
        "---",
        "",
    ]

    # ── 一、市场优先级总览 ────────────────────────────────────────────────────
    lines += ["## 一、市场优先级总览", ""]
    priority_cn = {"High": "高", "Medium": "中", "Low": "低"}
    for mp in plan.market_priorities:
        lines.append(
            f"| 第{mp.priority_rank}优先级 | **{mp.market}** | "
            f"契合度 {mp.market_fit_score}/100 | {priority_cn.get(mp.launch_priority, mp.launch_priority)}优先级 |"
        )
    lines += ["", "---", ""]

    # ── 二、各国摘要 ──────────────────────────────────────────────────────────
    lines += ["## 二、各国摘要", ""]

    for cp in sorted_plans:
        rank = priority_order.get(cp.market, "-")
        lines += [
            f"## {cp.market}（第{rank}优先级 · 契合度 {cp.market_fit_score}/100）",
            "",
        ]

        lines.append(f"- **定位方向**：{cp.primary_positioning}")
        lines.append(f"- **目标客群**：{cp.target_customer}")
        if cp.top_selling_points:
            lines.append("- **核心卖点**：")
            for sp in cp.top_selling_points[:3]:
                lines.append(f"  - {sp}")

        if cp.localized_market_assets:
            local_assets = cp.localized_market_assets
            lines.append(f"- **目标语标题（{local_assets.target_language}）**：{local_assets.listing_title_local}")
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

    # ── 三、全球执行计划 ──────────────────────────────────────────────────────
    lines += ["## 三、四周执行计划", ""]
    if plan.weekly_execution_plan:
        wep = plan.weekly_execution_plan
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

    if enable_debate and plan.debate_history:
        lines += [
            "## 四、辩论说明",
            "",
            "- 详细辩论记录、各国专家回应与修正点已拆分到 `debate_details.md`。",
            "",
        ]

    if plan.memory_jobs:
        lines += [
            "## 五、Memory Jobs",
            "",
        ]
        for job in plan.memory_jobs:
            detail_path = job.decision_summary.get("detail_path", "") if job.decision_summary else ""
            line = f"- {job.market}: {job.status}（{job.job_id}，attempt {job.attempt_count}/{job.max_attempts}）"
            if detail_path:
                line += f" -> {detail_path}"
            lines.append(line)
        lines.append("")

    learned_markets = [
        market_snapshot
        for market_snapshot in memory_snapshot
        if market_snapshot.get("summary", {}).get("analysis_count", 0) > 0
    ]
    if learned_markets:
        lines += [
            "## 六、已沉淀的国家经验",
            "",
        ]
        for item in learned_markets:
            summary = item.get("summary", {})
            top_patterns = summary.get("top_patterns", [])
            procedural_hint_text = summary.get("procedural_hint_text", "")
            open_conflicts = item.get("open_conflicts", [])
            lines.append(
                f"### {item['market']}（analysis_count={summary.get('analysis_count', 0)}）"
            )
            if top_patterns:
                lines.append(f"- Top pattern: {top_patterns[0]}")
            if procedural_hint_text:
                lines.append(f"- Procedural: {procedural_hint_text}")
            if open_conflicts:
                lines.append(f"- Open conflicts: {len(open_conflicts)}")
            lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def _write_debate_details(global_plan, path: Path) -> None:
    from backend.schemas.global_plan import GlobalLaunchPlan
    plan: GlobalLaunchPlan = global_plan

    lines = [
        "# WorldSeller 辩论明细",
        "",
        f"**商品**：{plan.product_title}",
        "",
    ]

    for rd in plan.debate_history:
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WorldSeller CLI")
    parser.add_argument("product_json_path", nargs="?", help="Path to product JSON")
    parser.add_argument("--no-debate", action="store_true", help="Skip director debate rounds")
    parser.add_argument("--memory-job", dest="memory_job_id", help="Query a single memory job by job_id")
    parser.add_argument("--memory-status", dest="memory_product_id", help="Query memory jobs by product_id")
    parser.add_argument("--memory-run", dest="memory_run_dir", help="Query memory jobs by run_dir")
    parser.add_argument("--memory-cancel", dest="memory_cancel_id", help="Cancel a memory job by job_id")
    parser.add_argument("--memory-requeue", dest="memory_requeue_id", help="Requeue a memory job by job_id")
    parser.add_argument("--memory-conflicts", action="store_true", help="List memory conflicts")
    parser.add_argument("--memory-conflict-market", dest="memory_conflict_market", help="Filter memory conflicts by market")
    parser.add_argument("--memory-conflict-status", dest="memory_conflict_status", help="Filter memory conflicts by status")
    parser.add_argument("--memory-conflict-resolve", dest="memory_conflict_resolve_id", type=int, help="Resolve a memory conflict by id")
    parser.add_argument("--memory-conflict-ignore", dest="memory_conflict_ignore_id", type=int, help="Ignore a memory conflict by id")
    parser.add_argument("--memory-conflict-reopen", dest="memory_conflict_reopen_id", type=int, help="Reopen a memory conflict by id")
    parser.add_argument("--refresh-run", dest="refresh_run_dir", help="Refresh run artifacts from latest memory job statuses")
    parsed = parser.parse_args()

    if parsed.memory_job_id:
        asyncio.run(show_memory_job_status(job_id=parsed.memory_job_id))
        sys.exit(0)

    if parsed.memory_product_id:
        asyncio.run(show_memory_job_status(product_id=parsed.memory_product_id))
        sys.exit(0)

    if parsed.memory_run_dir:
        asyncio.run(show_memory_job_status(run_dir=parsed.memory_run_dir))
        sys.exit(0)

    if parsed.memory_cancel_id:
        asyncio.run(control_memory_job(job_id=parsed.memory_cancel_id, action="cancel"))
        sys.exit(0)

    if parsed.memory_requeue_id:
        asyncio.run(control_memory_job(job_id=parsed.memory_requeue_id, action="requeue"))
        sys.exit(0)

    if parsed.memory_conflicts:
        asyncio.run(
            show_memory_conflicts(
                market=parsed.memory_conflict_market,
                status=parsed.memory_conflict_status,
            )
        )
        sys.exit(0)

    if parsed.memory_conflict_resolve_id is not None:
        asyncio.run(control_memory_conflict(conflict_id=parsed.memory_conflict_resolve_id, action="resolve"))
        sys.exit(0)

    if parsed.memory_conflict_ignore_id is not None:
        asyncio.run(control_memory_conflict(conflict_id=parsed.memory_conflict_ignore_id, action="ignore"))
        sys.exit(0)

    if parsed.memory_conflict_reopen_id is not None:
        asyncio.run(control_memory_conflict(conflict_id=parsed.memory_conflict_reopen_id, action="reopen"))
        sys.exit(0)

    if parsed.refresh_run_dir:
        asyncio.run(refresh_run_artifacts(parsed.refresh_run_dir))
        sys.exit(0)

    if not parsed.product_json_path:
        parser.print_usage()
        sys.exit(1)

    if parsed.no_debate:
        logger.info("Debate disabled — skipping director debate rounds.")

    asyncio.run(run(parsed.product_json_path, not parsed.no_debate))
