"""
Background memory job orchestration.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import CountryMemoryJob
from backend.db.session import AsyncSessionLocal, commit_with_retry
from backend.memory.pipeline import run_memory_pipeline
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import MemoryJobStatus
from backend.schemas.product import ProductProfile

logger = logging.getLogger(__name__)


async def enqueue_memory_jobs(
    *,
    product_profile: ProductProfile,
    country_plans: list[CountryLaunchPlan],
    session: AsyncSession,
    platform: str | None,
    run_dir: Path | None = None,
) -> list[MemoryJobStatus]:
    jobs: list[CountryMemoryJob] = []
    for plan in country_plans:
        job = CountryMemoryJob(
            job_id=f"memjob_{uuid.uuid4().hex[:12]}",
            product_id=product_profile.product_id,
            market=plan.market,
            category=product_profile.category,
            status="queued",
            platform=platform,
            product_profile_json=json.dumps(product_profile.model_dump(), ensure_ascii=False),
            country_plan_json=json.dumps(plan.model_dump(), ensure_ascii=False),
            run_dir=str(run_dir) if run_dir else None,
            attempt_count=0,
            max_attempts=settings.MEMORY_JOB_MAX_ATTEMPTS,
        )
        session.add(job)
        jobs.append(job)

    await commit_with_retry(session)

    job_statuses = [
        _job_to_status(job)
        for job in jobs
    ]

    _write_job_snapshot(run_dir, job_statuses)

    for job in jobs:
        _start_memory_job_process(job.job_id)

    return job_statuses


def _start_memory_job_process(job_id: str) -> None:
    env = os.environ.copy()
    command = [
        sys.executable,
        "-m",
        "backend.memory.job_runner",
        "--job-id",
        job_id,
    ]
    subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[2],
        env=env,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def _run_memory_job(
    *,
    job_id: str,
) -> None:
    async with AsyncSessionLocal() as session:
        job = await _get_job(session, job_id)
        if job is None:
            logger.warning("Memory job %s disappeared before start.", job_id)
            return
        if job.status == "canceled":
            logger.info("Memory job %s canceled before start.", job_id)
            _write_single_job_snapshot(job)
            return

        product_profile = ProductProfile(**json.loads(job.product_profile_json or "{}"))
        country_plan = CountryLaunchPlan(**json.loads(job.country_plan_json or "{}"))
        platform = job.platform
        run_dir = job.run_dir
        await _wait_for_memory_job_slot(session, job_id)
        job = await _get_job(session, job_id)
        if job is None:
            logger.warning("Memory job %s disappeared before execution.", job_id)
            return
        if job.status == "canceled":
            logger.info("Memory job %s canceled before execution.", job_id)
            _write_single_job_snapshot(job)
            return

        job.status = "running"
        job.attempt_count = (job.attempt_count or 0) + 1
        job.started_at = datetime.utcnow()
        job.error_message = ""
        await commit_with_retry(session)
        _write_single_job_snapshot(job)

        try:
            artifacts = await run_memory_pipeline(
                product_profile=product_profile,
                country_plan=country_plan,
                session=session,
                platform=platform,
                chroma_client=None,
            )
            detail_path = _write_job_detail_file(
                run_dir=run_dir,
                job_id=job_id,
                market=country_plan.market,
                export_payload=artifacts.export_payload,
            )
            summary_payload = dict(artifacts.export_payload.get("decision_summary", {}))
            summary_payload["detail_path"] = detail_path or ""
            warning_message = str(summary_payload.get("warning_message", "") or "").strip()
            truncated_output = bool(summary_payload.get("truncated_output"))
            job.status = "completed_partial" if truncated_output else "completed"
            job.finished_at = datetime.utcnow()
            job.error_message = warning_message
            job.decision_summary = json.dumps(summary_payload, ensure_ascii=False)
            await commit_with_retry(session)
            _write_job_trace(run_dir, job_id, country_plan.market, job.status, job.decision_summary, warning_message)
            _write_single_job_snapshot(job)
        except Exception as exc:
            await session.rollback()
            job = await _get_job(session, job_id)
            if job is None:
                logger.warning("Memory job %s missing after failure.", job_id)
                return
            if (job.attempt_count or 0) < (job.max_attempts or settings.MEMORY_JOB_MAX_ATTEMPTS):
                job.status = "queued"
                job.finished_at = None
                job.error_message = str(exc)
                await commit_with_retry(session)
                _write_job_trace(run_dir, job_id, country_plan.market, "retrying", "{}", str(exc))
                _write_single_job_snapshot(job)
                _start_memory_job_process(job_id)
                logger.warning(
                    "[%s] Background memory job retry scheduled (%d/%d): %s",
                    country_plan.market,
                    job.attempt_count,
                    job.max_attempts,
                    exc,
                )
                return

            job.status = "failed"
            job.finished_at = datetime.utcnow()
            job.error_message = str(exc)
            await commit_with_retry(session)
            _write_job_trace(run_dir, job_id, country_plan.market, job.status, "{}", str(exc))
            _write_single_job_snapshot(job)
            logger.warning("[%s] Background memory job failed: %s", country_plan.market, exc, exc_info=True)


async def _get_job(session: AsyncSession, job_id: str) -> CountryMemoryJob | None:
    result = await session.execute(
        select(CountryMemoryJob).where(CountryMemoryJob.job_id == job_id).limit(1)
    )
    return result.scalar_one_or_none()


async def get_memory_job_status(job_id: str) -> MemoryJobStatus | None:
    async with AsyncSessionLocal() as session:
        row = await _get_job(session, job_id)
        if row is None:
            return None
        return _job_to_status(row)


async def list_memory_jobs_by_product(product_id: str) -> list[MemoryJobStatus]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(CountryMemoryJob).where(
                CountryMemoryJob.product_id == product_id
            ).order_by(CountryMemoryJob.created_at.asc(), CountryMemoryJob.id.asc())
        )
        return [_job_to_status(row) for row in result.scalars().all()]


async def list_memory_jobs_by_run_dir(run_dir: str) -> list[MemoryJobStatus]:
    input_path = Path(run_dir)
    candidate_run_dirs = {
        str(input_path),
        str(input_path.resolve()),
    }
    try:
        candidate_run_dirs.add(str(input_path.relative_to(Path.cwd())))
    except ValueError:
        pass

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(CountryMemoryJob).where(
                CountryMemoryJob.run_dir.in_(sorted(candidate_run_dirs))
            ).order_by(CountryMemoryJob.created_at.asc(), CountryMemoryJob.id.asc())
        )
        return [_job_to_status(row) for row in result.scalars().all()]


async def cancel_memory_job(job_id: str) -> MemoryJobStatus | None:
    async with AsyncSessionLocal() as session:
        row = await _get_job(session, job_id)
        if row is None:
            return None
        if row.status in {"completed", "completed_partial"}:
            return _job_to_status(row)

        row.status = "canceled"
        row.finished_at = datetime.utcnow()
        row.error_message = row.error_message or "canceled_by_user"
        await commit_with_retry(session)
        _write_single_job_snapshot(row)
        return _job_to_status(row)


async def requeue_memory_job(job_id: str) -> MemoryJobStatus | None:
    async with AsyncSessionLocal() as session:
        row = await _get_job(session, job_id)
        if row is None:
            return None
        if row.status == "running":
            return _job_to_status(row)

        row.status = "queued"
        row.error_message = ""
        row.finished_at = None
        row.decision_summary = "{}"
        row.attempt_count = 0
        await commit_with_retry(session)
        _write_single_job_snapshot(row)
        _start_memory_job_process(job_id)
        return _job_to_status(row)


async def _wait_for_memory_job_slot(session: AsyncSession, job_id: str) -> None:
    while True:
        current_job = await _get_job(session, job_id)
        if current_job is None:
            return

        running_count_result = await session.execute(
            select(func.count(CountryMemoryJob.id)).where(
                CountryMemoryJob.status == "running"
            )
        )
        running_count = running_count_result.scalar_one()

        if running_count < settings.MEMORY_JOB_MAX_CONCURRENCY:
            return

        await session.rollback()
        await asyncio.sleep(1.0)


def _write_job_trace(
    run_dir: str | None,
    job_id: str,
    market: str,
    status: str,
    decision_summary: str,
    error_message: str,
) -> None:
    if not run_dir:
        return
    path = Path(run_dir) / "memory_jobs.jsonl"
    payload = {
        "job_id": job_id,
        "market": market,
        "status": status,
        "decision_summary": json.loads(decision_summary or "{}"),
        "error_message": error_message,
        "timestamp": datetime.utcnow().isoformat(),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _write_job_detail_file(
    *,
    run_dir: str | None,
    job_id: str,
    market: str,
    export_payload: dict,
) -> str:
    if not run_dir or not export_payload:
        return ""
    detail_dir = Path(run_dir) / "memory_job_details"
    detail_dir.mkdir(parents=True, exist_ok=True)
    path = detail_dir / f"{job_id}.json"
    payload = {
        "job_id": job_id,
        "market": market,
        "generated_at": datetime.utcnow().isoformat(),
        **export_payload,
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(path)


def _job_to_status(job: CountryMemoryJob) -> MemoryJobStatus:
    return MemoryJobStatus(
        job_id=job.job_id,
        market=job.market,
        status=job.status,
        error_message=job.error_message or "",
        attempt_count=job.attempt_count or 0,
        max_attempts=job.max_attempts or settings.MEMORY_JOB_MAX_ATTEMPTS,
        decision_summary=json.loads(job.decision_summary or "{}"),
        product_id=job.product_id or "",
        run_dir=job.run_dir or "",
    )


def _write_single_job_snapshot(job: CountryMemoryJob) -> None:
    if not job.run_dir:
        return
    _write_job_snapshot(Path(job.run_dir), [_job_to_status(job)])


def _write_job_snapshot(run_dir: Path | None, job_statuses: list[MemoryJobStatus]) -> None:
    if run_dir is None:
        return
    path = run_dir / "memory_jobs_status.json"
    existing_by_id: dict[str, dict] = {}
    if path.exists():
        try:
            existing_items = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(existing_items, list):
                existing_by_id = {
                    item["job_id"]: item
                    for item in existing_items
                    if isinstance(item, dict) and item.get("job_id")
                }
        except Exception:
            existing_by_id = {}

    for status in job_statuses:
        existing_by_id[status.job_id] = status.model_dump()

    merged_items = sorted(existing_by_id.values(), key=lambda item: (item.get("market", ""), item.get("job_id", "")))
    path.write_text(
        json.dumps(merged_items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


async def run_memory_job_by_id(job_id: str) -> None:
    await _run_memory_job(job_id=job_id)
