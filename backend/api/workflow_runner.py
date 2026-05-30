from __future__ import annotations

import argparse
import json
import logging
import traceback
from datetime import datetime
from pathlib import Path

from backend.db.models import WorkflowRun
from backend.db.session import AsyncSessionLocal, commit_with_retry, init_db
from backend.export.artifacts import build_memory_market_snapshots, read_json_if_exists, write_debate_details, write_report
from backend.knowledge.chroma_service import index_knowledge_base, init_chroma
from backend.memory.seed_loader import load_seeds
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import GlobalLaunchPlan
from backend.schemas.product import ProductInput
from backend.workflow.graph import run_workflow
from backend.workflow.progress import append_workflow_event
from backend.workflow.checkpoint import build_workflow_checkpointer, workflow_checkpoint_exists, workflow_checkpoint_path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a single API workflow run.")
    parser.add_argument("--run-id", required=True)
    return parser.parse_args()


async def _get_run(run_id: str) -> WorkflowRun | None:
    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        return result.scalar_one_or_none()


async def run_workflow_run(run_id: str) -> None:
    await init_db()
    resume_from_checkpoint = False
    run_path = Path("output/api_runs") / f"run_{run_id}"
    async with AsyncSessionLocal() as session:
        from sqlalchemy import select

        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            logger.warning("WorkflowRun %s not found.", run_id)
            return
        if row.status == "canceled":
            return
        run_path = Path(row.run_dir or "")
        run_path.mkdir(parents=True, exist_ok=True)
        resume_from_checkpoint = workflow_checkpoint_exists(run_path)
        row.status = "running"
        if row.started_at is None:
            row.started_at = datetime.utcnow()
        row.finished_at = None
        row.error_message = ""
        existing_summary = json.loads(row.output_summary_json or "{}")
        existing_summary.update(
            {
                "current_step": existing_summary.get("current_step", "product_node"),
                "workflow_status_hint": "resuming" if resume_from_checkpoint else "starting",
                "checkpoint_available": resume_from_checkpoint,
                "checkpoint_path": str(workflow_checkpoint_path(run_path) or ""),
                "resumed_from_checkpoint": resume_from_checkpoint,
            }
        )
        row.output_summary_json = json.dumps(existing_summary, ensure_ascii=False)
        await commit_with_retry(session)
        await append_workflow_event(
            session,
            run_id=run_id,
            step_name="workflow_run",
            status="started",
            message="工作流恢复执行" if resume_from_checkpoint else "工作流开始执行",
            payload={"resume_from_checkpoint": resume_from_checkpoint},
        )

        product_input = ProductInput(**json.loads(row.product_input_json or "{}"))

    try:
        chroma_client = await init_chroma()
        await index_knowledge_base(chroma_client)
        checkpointer = build_workflow_checkpointer(run_path)
        async with AsyncSessionLocal() as session:
            await load_seeds(session)
            global_plan = await run_workflow(
                product_input=product_input,
                session=session,
                chroma_client=chroma_client,
                enable_debate=bool(row.enable_debate),
                run_dir=run_path,
                run_id=run_id,
                checkpointer=checkpointer,
                resume=resume_from_checkpoint,
            )

        plan_json_path = run_path / "global_plan.json"
        plan_json_path.write_text(json.dumps(global_plan.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        country_plans: list[CountryLaunchPlan] = []
        country_plan_items = read_json_if_exists(run_path / "country_plans.json", [])
        if isinstance(country_plan_items, list):
            for item in country_plan_items:
                try:
                    country_plans.append(CountryLaunchPlan(**item))
                except Exception as exc:
                    logger.warning("Skip invalid country plan for run %s: %s", run_id, exc)
        async with AsyncSessionLocal() as session:
            memory_snapshot = await build_memory_market_snapshots(country_plans, session)
        (run_path / "memory_market_snapshots.json").write_text(json.dumps(memory_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        write_report(global_plan, country_plans, run_path / "report.md", bool(row.enable_debate), memory_snapshot)
        if bool(row.enable_debate) and global_plan.debate_history:
            write_debate_details(global_plan, run_path / "debate_details.md")

        async with AsyncSessionLocal() as session:
            from sqlalchemy import select

            result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
            row = result.scalar_one_or_none()
            if row is None:
                return
            existing_summary = json.loads(row.output_summary_json or "{}")
            existing_summary.update(
                {
                    "market_count": len(global_plan.market_priorities),
                    "debate_rounds_completed": global_plan.debate_rounds_completed,
                    "memory_job_count": len(global_plan.memory_jobs),
                    "partial_failure": global_plan.partial_failure,
                    "warning_count": len(global_plan.warnings),
                    "workflow_status_hint": "completed",
                    "checkpoint_available": workflow_checkpoint_exists(run_path),
                    "checkpoint_path": str(workflow_checkpoint_path(run_path) or ""),
                    "resumed_from_checkpoint": resume_from_checkpoint,
                }
            )
            row.product_id = global_plan.product_id
            row.product_title = global_plan.product_title
            row.status = "completed"
            row.finished_at = datetime.utcnow()
            row.output_summary_json = json.dumps(existing_summary, ensure_ascii=False)
            await commit_with_retry(session)
            await append_workflow_event(
                session,
                run_id=run_id,
                step_name="workflow_run",
                status="completed",
                message="工作流执行完成",
                payload=existing_summary,
            )
    except Exception as exc:
        failure_payload = {
            "run_id": run_id,
            "error_message": str(exc),
            "traceback": traceback.format_exc(),
            "failed_at": datetime.utcnow().isoformat(),
        }
        if run_path:
            (run_path / "run_failure.json").write_text(
                json.dumps(failure_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        async with AsyncSessionLocal() as session:
            from sqlalchemy import select

            result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
            row = result.scalar_one_or_none()
            if row is None:
                return
            row.status = "failed"
            row.finished_at = datetime.utcnow()
            row.error_message = str(exc)
            existing_summary = json.loads(row.output_summary_json or "{}")
            existing_summary.update(
                {
                    "workflow_status_hint": "failed",
                    "checkpoint_available": workflow_checkpoint_exists(run_path),
                    "checkpoint_path": str(workflow_checkpoint_path(run_path) or ""),
                    "resumed_from_checkpoint": resume_from_checkpoint,
                }
            )
            row.output_summary_json = json.dumps(existing_summary, ensure_ascii=False)
            await commit_with_retry(session)
            await append_workflow_event(
                session,
                run_id=run_id,
                step_name="workflow_run",
                status="failed",
                message=f"工作流执行失败：{exc}",
                payload={"error_message": str(exc)},
            )
        logger.exception("Workflow run %s failed", run_id)


def main() -> None:
    args = _parse_args()
    import asyncio

    asyncio.run(run_workflow_run(args.run_id))


if __name__ == "__main__":
    main()
