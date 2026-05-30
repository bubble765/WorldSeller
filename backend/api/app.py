from __future__ import annotations

import base64
import json
import logging
import os
import signal
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse
from sqlalchemy import select
from sqlalchemy import delete

from backend.api.schemas import (
    CountryMemoryOverviewResponse,
    ConflictStatusResponse,
    FeatureFlagsResponse,
    HealthResponse,
    MemoryJobQueryResponse,
    MemoryEpisodeSummary,
    MemoryPatternSummary,
    ProceduralMemorySummary,
    ProductDetail,
    ProductCreateRequest,
    ProductSummary,
    RunMemoryContextRecord,
    RunMemoryContextsResponse,
    RunCountryPlansResponse,
    RunLogsResponse,
    RunMemorySnapshotsResponse,
    RunTextArtifactsResponse,
    RunWebResearchRecord,
    RunWebResearchResponse,
    ValidationSuiteArtifactsResponse,
    ValidationSuiteCreateRequest,
    ValidationSuiteDetail,
    ValidationSuiteProgressResponse,
    ValidationSuiteSummary,
    WorkflowRunEventRecord,
    WorkflowRunCreateRequest,
    WorkflowRunDetail,
    WorkflowRunResult,
    WorkflowRunStatusResponse,
    WorkflowRunSummary,
)
from backend.config import settings
from backend.agents.product_agent import run_product_agent
from backend.db.models import (
    CountryExpertSummary,
    CountryEpisodeMemory,
    CountryMemoryConflict,
    CountryPatternMemory,
    CountryProceduralMemory,
    Product,
    ValidationSuiteRun,
    WorkflowRun,
    WorkflowRunEvent,
)
from backend.db.session import AsyncSessionLocal, commit_with_retry, init_db
from backend.export.artifacts import clear_run_artifacts, read_json_dir, read_json_if_exists, read_run_artifacts
from backend.export.artifacts import build_memory_market_snapshots, write_report, write_debate_details
from backend.schemas.country import CountryLaunchPlan
from backend.schemas.global_plan import GlobalLaunchPlan
from backend.memory import (
    cancel_memory_job,
    get_memory_job_status,
    list_memory_conflicts,
    list_memory_jobs_by_product,
    list_memory_jobs_by_run_dir,
    requeue_memory_job,
    update_memory_conflict_status,
)
from backend.workflow.progress import append_workflow_event
from backend.workflow.checkpoint import workflow_checkpoint_exists, workflow_checkpoint_path
from backend.utils.cos_client import build_product_image_object_key, upload_bytes_to_cos


app = FastAPI(title="WorldSeller API", version="1.0.0")
logger = logging.getLogger(__name__)
app.mount("/media", StaticFiles(directory="output", check_dir=False), name="media")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _workflow_initial_summary(*, run_dir: Path, workflow_status_hint: str = "queued") -> dict:
    return {
        "workflow_status_hint": workflow_status_hint,
        "checkpoint_available": False,
        "checkpoint_path": str(workflow_checkpoint_path(run_dir) or ""),
        "resumed_from_checkpoint": False,
        "restarted_from_scratch": workflow_status_hint == "restart_queued",
    }


def _spawn_workflow_process(*, run_id: str, run_dir: Path) -> subprocess.Popen:
    run_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = run_dir / "stdout.log"
    stderr_path = run_dir / "stderr.log"
    stdout_handle = stdout_path.open("a", encoding="utf-8")
    stderr_handle = stderr_path.open("a", encoding="utf-8")
    try:
        return subprocess.Popen(
            [sys.executable, "-m", "backend.api.workflow_runner", "--run-id", run_id],
            cwd=Path(__file__).resolve().parents[2],
            start_new_session=True,
            stdout=stdout_handle,
            stderr=stderr_handle,
            text=True,
        )
    finally:
        stdout_handle.close()
        stderr_handle.close()


def _decode_data_url(data_url: str) -> tuple[str, bytes]:
    if not data_url.startswith("data:") or "," not in data_url:
        raise HTTPException(status_code=400, detail="invalid image data url")
    header, encoded = data_url.split(",", 1)
    media_type = header[5:].split(";")[0] or "image/jpeg"
    try:
        return media_type, base64.b64decode(encoded)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid image payload: {exc}") from exc


def _image_suffix(media_type: str, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return suffix
    if media_type == "image/png":
        return ".png"
    if media_type == "image/webp":
        return ".webp"
    return ".jpg"


def _build_public_image_url(path: Path) -> str:
    public_base = settings.PUBLIC_BASE_URL.strip().rstrip("/")
    if not public_base:
        return ""
    try:
        relative_path = path.resolve().relative_to(Path("output").resolve())
    except ValueError:
        return ""
    return f"{public_base}/media/{relative_path.as_posix()}"


def _prepare_product_input_assets(product_input, *, output_dir: Path):
    image_inputs = list(product_input.image_inputs or [])
    if not image_inputs:
        return product_input.model_copy(
            update={
                "image_inputs": [],
                "image_paths": list(product_input.image_paths or []),
                "image_urls": list(product_input.image_urls or []),
                "image_fingerprints": list(product_input.image_fingerprints or []),
            },
            deep=True,
        )

    image_dir = output_dir / "uploads"
    image_dir.mkdir(parents=True, exist_ok=True)
    image_paths: list[str] = []
    image_urls: list[str] = []
    image_fingerprints: list[str] = []

    for index, image_input in enumerate(image_inputs[:3], start=1):
        media_type, payload = _decode_data_url(image_input.data_url)
        fingerprint = uuid.uuid5(uuid.NAMESPACE_OID, payload.hex()[:128]).hex[:16]
        suffix = _image_suffix(media_type, image_input.filename)
        filename = f"product_{index}_{fingerprint}{suffix}"
        path = image_dir / filename
        path.write_bytes(payload)
        image_paths.append(str(path))
        cos_object_key = build_product_image_object_key(output_dir=output_dir, filename=filename)
        try:
            public_url = upload_bytes_to_cos(
                payload=payload,
                object_key=cos_object_key,
                content_type=media_type,
            )
        except Exception as exc:
            logger.warning(
                "COS upload failed for %s, falling back to local asset: %s",
                filename,
                exc,
            )
            public_url = ""
        if not public_url:
            public_url = _build_public_image_url(path)
        if public_url:
            image_urls.append(public_url)
        image_fingerprints.append(fingerprint)

    return product_input.model_copy(
        update={
            "image_inputs": [],
            "image_paths": image_paths,
            "image_urls": image_urls,
            "image_fingerprints": image_fingerprints,
        },
        deep=True,
    )


@app.on_event("startup")
async def _startup() -> None:
    await init_db()


@app.get("/api/v1/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        database_ready=True,
        chroma_ready=Path(settings.CHROMA_PERSIST_DIR).exists(),
        timestamp=datetime.utcnow(),
    )


@app.get("/api/v1/system/features", response_model=FeatureFlagsResponse)
async def get_feature_flags() -> FeatureFlagsResponse:
    return FeatureFlagsResponse(
        enable_debate_default=True,
        enable_memory_retrieval=settings.ENABLE_MEMORY_RETRIEVAL,
        enable_memory_jobs=settings.ENABLE_MEMORY_JOBS,
        enable_country_web_research=settings.ENABLE_COUNTRY_WEB_RESEARCH,
        web_search_provider=settings.WEB_SEARCH_PROVIDER,
        web_search_timeout_seconds=settings.WEB_SEARCH_TIMEOUT_SECONDS,
        web_search_max_results_per_query=settings.WEB_SEARCH_MAX_RESULTS_PER_QUERY,
        web_search_max_queries_per_market=settings.WEB_SEARCH_MAX_QUERIES_PER_MARKET,
    )


@app.post("/api/v1/workflows/runs", response_model=WorkflowRunSummary)
async def create_workflow_run(request: WorkflowRunCreateRequest) -> WorkflowRunSummary:
    run_id = f"wf_{uuid.uuid4().hex[:12]}"
    run_dir = Path("output/api_runs") / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    prepared_input = _prepare_product_input_assets(request.product_input, output_dir=run_dir)
    async with AsyncSessionLocal() as session:
        row = WorkflowRun(
            run_id=run_id,
            product_title=prepared_input.title,
            status="queued",
            enable_debate=1 if request.enable_debate else 0,
            product_input_json=json.dumps(prepared_input.model_dump(), ensure_ascii=False),
            run_dir=str(run_dir),
            output_summary_json=json.dumps(_workflow_initial_summary(run_dir=run_dir), ensure_ascii=False),
        )
        session.add(row)
        await commit_with_retry(session)

    process = _spawn_workflow_process(run_id=run_id, run_dir=run_dir)
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one()
        row.process_id = process.pid
        await commit_with_retry(session)
        return _workflow_row_to_summary(row)


@app.get("/api/v1/products", response_model=list[ProductSummary])
async def list_products(
    category: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ProductSummary]:
    async with AsyncSessionLocal() as session:
        stmt = select(Product).order_by(Product.created_at.desc()).offset(offset).limit(limit)
        if category:
            stmt = stmt.where(Product.category == category)
        result = await session.execute(stmt)
        return [
            ProductSummary(
                product_id=row.id,
                title=row.title,
                category=row.category,
                created_at=row.created_at,
            )
            for row in result.scalars().all()
        ]


@app.post("/api/v1/products", response_model=ProductDetail)
async def create_product(request: ProductCreateRequest) -> ProductDetail:
    temp_dir = Path("output/product_inputs") / f"product_{uuid.uuid4().hex[:12]}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    prepared_input = _prepare_product_input_assets(request.product_input, output_dir=temp_dir)
    profile = await run_product_agent(prepared_input)
    async with AsyncSessionLocal() as session:
        row = Product(
            id=profile.product_id,
            title=profile.title,
            category=profile.category,
            profile_json=json.dumps(profile.model_dump(), ensure_ascii=False),
        )
        session.add(row)
        await commit_with_retry(session)
        return ProductDetail(
            product_id=row.id,
            title=row.title,
            category=row.category,
            created_at=row.created_at,
            profile=json.loads(row.profile_json or "{}"),
        )


@app.get("/api/v1/products/{product_id}", response_model=ProductDetail)
async def get_product(product_id: str) -> ProductDetail:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Product).where(Product.id == product_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="product not found")
        return ProductDetail(
            product_id=row.id,
            title=row.title,
            category=row.category,
            created_at=row.created_at,
            profile=json.loads(row.profile_json or "{}"),
        )


@app.get("/api/v1/workflows/runs", response_model=list[WorkflowRunSummary])
async def list_workflow_runs(
    status: str | None = None,
    product_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[WorkflowRunSummary]:
    async with AsyncSessionLocal() as session:
        stmt = select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).offset(offset).limit(limit)
        if status:
            stmt = stmt.where(WorkflowRun.status == status)
        if product_id:
            stmt = stmt.where(WorkflowRun.product_id == product_id)
        result = await session.execute(stmt)
        return [_workflow_row_to_summary(item) for item in result.scalars().all()]


@app.get("/api/v1/workflows/runs/{run_id}", response_model=WorkflowRunDetail)
async def get_workflow_run(run_id: str) -> WorkflowRunDetail:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        return _workflow_row_to_detail(row)


@app.get("/api/v1/workflows/runs/{run_id}/status", response_model=WorkflowRunStatusResponse)
async def get_workflow_run_status(run_id: str) -> WorkflowRunStatusResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        events_result = await session.execute(
            select(WorkflowRunEvent)
            .where(WorkflowRunEvent.run_id == run_id)
            .order_by(WorkflowRunEvent.created_at.asc(), WorkflowRunEvent.id.asc())
        )
        events = events_result.scalars().all()
        return _workflow_status_response(row, events)


@app.get("/api/v1/workflows/runs/{run_id}/events/stream")
async def stream_workflow_run_events(run_id: str, after_id: int = Query(default=0, ge=0)):
    async def event_generator():
        last_seen_id = after_id
        terminal_statuses = {"completed", "failed", "canceled"}
        while True:
            async with AsyncSessionLocal() as session:
                run_result = await session.execute(
                    select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1)
                )
                row = run_result.scalar_one_or_none()
                if row is None:
                    yield {
                        "event": "error",
                        "data": json.dumps({"message": "workflow run not found"}, ensure_ascii=False),
                    }
                    return

                event_result = await session.execute(
                    select(WorkflowRunEvent)
                    .where(WorkflowRunEvent.run_id == run_id, WorkflowRunEvent.id > last_seen_id)
                    .order_by(WorkflowRunEvent.id.asc())
                )
                events = event_result.scalars().all()
                for item in events:
                    last_seen_id = item.id
                    yield {
                        "id": str(item.id),
                        "event": item.step_name,
                        "data": json.dumps(
                            {
                                "id": item.id,
                                "run_id": run_id,
                                "step_name": item.step_name,
                                "status": item.status,
                                "market": item.market or "",
                                "message": item.message or "",
                                "payload": json.loads(item.payload_json or "{}"),
                                "created_at": item.created_at.isoformat() if item.created_at else None,
                            },
                            ensure_ascii=False,
                        ),
                    }

                if row.status in terminal_statuses:
                    yield {
                        "event": "run_status",
                        "data": json.dumps({"run_id": run_id, "status": row.status}, ensure_ascii=False),
                    }
                    return

            import asyncio

            await asyncio.sleep(1.0)

    return EventSourceResponse(event_generator())


@app.get("/api/v1/workflows/runs/{run_id}/result", response_model=WorkflowRunResult)
async def get_workflow_run_result(run_id: str) -> WorkflowRunResult:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        artifacts = read_run_artifacts(row.run_dir) if row.run_dir else {}
        return WorkflowRunResult(run=_workflow_row_to_detail(row), artifacts=artifacts)


@app.get("/api/v1/workflows/runs/{run_id}/texts", response_model=RunTextArtifactsResponse)
async def get_workflow_run_texts(run_id: str) -> RunTextArtifactsResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        artifacts = read_run_artifacts(row.run_dir) if row.run_dir else {}
        return RunTextArtifactsResponse(
            run_id=run_id,
            report_md=artifacts.get("report_md", ""),
            debate_details_md=artifacts.get("debate_details_md", ""),
        )


@app.get("/api/v1/workflows/runs/{run_id}/logs", response_model=RunLogsResponse)
async def get_workflow_run_logs(run_id: str) -> RunLogsResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        artifacts = read_run_artifacts(row.run_dir) if row.run_dir else {}
        return RunLogsResponse(
            run_id=run_id,
            stdout_log=artifacts.get("stdout_log", ""),
            stderr_log=artifacts.get("stderr_log", ""),
        )


@app.get("/api/v1/workflows/runs/{run_id}/country-plans", response_model=RunCountryPlansResponse)
async def get_workflow_run_country_plans(run_id: str) -> RunCountryPlansResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        artifacts = read_run_artifacts(row.run_dir) if row.run_dir else {}
        return RunCountryPlansResponse(
            run_id=run_id,
            country_plans=artifacts.get("country_plans", []),
        )


@app.get("/api/v1/workflows/runs/{run_id}/memory-snapshots", response_model=RunMemorySnapshotsResponse)
async def get_workflow_run_memory_snapshots(run_id: str) -> RunMemorySnapshotsResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        artifacts = read_run_artifacts(row.run_dir) if row.run_dir else {}
        return RunMemorySnapshotsResponse(
            run_id=run_id,
            memory_market_snapshots=artifacts.get("memory_market_snapshots", []),
        )


@app.get("/api/v1/workflows/runs/{run_id}/memory-contexts", response_model=RunMemoryContextsResponse)
async def get_workflow_run_memory_contexts(run_id: str) -> RunMemoryContextsResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        run_dir = Path(row.run_dir or "")
        context_dir = run_dir / "memory_contexts"
        items: list[RunMemoryContextRecord] = []
        if context_dir.exists():
            for path in sorted(context_dir.glob("*.json")):
                payload = read_json_if_exists(path, {})
                if not payload:
                    continue
                items.append(RunMemoryContextRecord(**payload))
        return RunMemoryContextsResponse(
            run_id=run_id,
            run_dir=row.run_dir or "",
            items=items,
        )


@app.get("/api/v1/workflows/runs/{run_id}/web-research", response_model=RunWebResearchResponse)
async def get_workflow_run_web_research(run_id: str) -> RunWebResearchResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        run_dir = Path(row.run_dir or "")
        items = [RunWebResearchRecord(**payload) for payload in read_json_dir(run_dir / "web_research")]
        return RunWebResearchResponse(
            run_id=run_id,
            run_dir=row.run_dir or "",
            items=items,
        )


@app.post("/api/v1/workflows/runs/{run_id}/cancel", response_model=WorkflowRunSummary)
async def cancel_workflow_run(run_id: str) -> WorkflowRunSummary:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        if row.process_id:
            try:
                os.killpg(row.process_id, signal.SIGTERM)
            except Exception:
                pass
        row.status = "canceled"
        row.finished_at = datetime.utcnow()
        await commit_with_retry(session)
        await append_workflow_event(
            session,
            run_id=run_id,
            step_name="workflow_run",
            status="failed",
            message="工作流已被取消",
            payload={"final_status": "canceled"},
        )
        return _workflow_row_to_summary(row)


@app.post("/api/v1/workflows/runs/{run_id}/resume", response_model=WorkflowRunSummary)
async def resume_workflow_run(run_id: str) -> WorkflowRunSummary:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        if row.status == "running":
            raise HTTPException(status_code=409, detail="workflow run is already running")
        if row.status == "completed":
            raise HTTPException(status_code=409, detail="completed workflow run does not need resume")

        run_dir = Path(row.run_dir or "")
        if not workflow_checkpoint_exists(run_dir):
            raise HTTPException(status_code=409, detail="workflow run has no checkpoint to resume")

    process = _spawn_workflow_process(run_id=run_id, run_dir=run_dir)

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one()
        row.process_id = process.pid
        row.status = "queued"
        row.error_message = ""
        row.finished_at = None
        summary = json.loads(row.output_summary_json or "{}")
        summary.update(
            {
                "workflow_status_hint": "resume_queued",
                "checkpoint_available": True,
                "checkpoint_path": str(workflow_checkpoint_path(run_dir) or ""),
                "resumed_from_checkpoint": True,
            }
        )
        row.output_summary_json = json.dumps(summary, ensure_ascii=False)
        await commit_with_retry(session)
        return _workflow_row_to_summary(row)


@app.post("/api/v1/workflows/runs/{run_id}/restart", response_model=WorkflowRunSummary)
async def restart_workflow_run(run_id: str) -> WorkflowRunSummary:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        if row.status == "running":
            raise HTTPException(status_code=409, detail="workflow run is already running")

        run_dir = Path(row.run_dir or "")
        run_dir.mkdir(parents=True, exist_ok=True)
        clear_run_artifacts(run_dir, keep_logs=False)
        await session.execute(delete(WorkflowRunEvent).where(WorkflowRunEvent.run_id == run_id))

        row.status = "queued"
        row.error_message = ""
        row.process_id = None
        row.product_id = None
        row.finished_at = None
        row.started_at = None
        row.output_summary_json = json.dumps(
            _workflow_initial_summary(run_dir=run_dir, workflow_status_hint="restart_queued"),
            ensure_ascii=False,
        )
        await commit_with_retry(session)
        await append_workflow_event(
            session,
            run_id=run_id,
            step_name="workflow_run",
            status="started",
            message="工作流已清空旧产物并重新排队",
            payload={"restart_mode": "from_scratch"},
        )

    process = _spawn_workflow_process(run_id=run_id, run_dir=run_dir)

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one()
        row.process_id = process.pid
        await commit_with_retry(session)
        return _workflow_row_to_summary(row)


@app.get("/api/v1/workflows/runs/{run_id}/artifacts")
async def get_workflow_artifacts(run_id: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        return JSONResponse(read_run_artifacts(row.run_dir) if row.run_dir else {})


@app.post("/api/v1/workflows/runs/{run_id}/refresh")
async def refresh_workflow_artifacts(run_id: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="workflow run not found")
        run_dir = Path(row.run_dir or "")
        global_plan_path = run_dir / "global_plan.json"
        country_plans_path = run_dir / "country_plans.json"
        if not global_plan_path.exists() or not country_plans_path.exists():
            raise HTTPException(status_code=400, detail="run artifacts not ready")
        global_plan = GlobalLaunchPlan(**json.loads(global_plan_path.read_text(encoding="utf-8")))
        country_plans = [CountryLaunchPlan(**item) for item in json.loads(country_plans_path.read_text(encoding="utf-8"))]
        if row.run_dir:
            global_plan.memory_jobs = await list_memory_jobs_by_run_dir(row.run_dir)
        memory_snapshot = await build_memory_market_snapshots(country_plans, session)
        (run_dir / "memory_jobs_status.json").write_text(
            json.dumps([item.model_dump() for item in global_plan.memory_jobs], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (run_dir / "memory_market_snapshots.json").write_text(
            json.dumps(memory_snapshot, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        write_report(global_plan, country_plans, run_dir / "report.md", bool(global_plan.debate_history), memory_snapshot)
        if global_plan.debate_history:
            write_debate_details(global_plan, run_dir / "debate_details.md")
        return JSONResponse(read_run_artifacts(run_dir))


@app.get("/api/v1/memory/jobs", response_model=MemoryJobQueryResponse)
async def query_memory_jobs(job_id: str | None = None, product_id: str | None = None, run_dir: str | None = None) -> MemoryJobQueryResponse:
    if job_id:
        item = await get_memory_job_status(job_id)
        return MemoryJobQueryResponse(items=[item] if item else [])
    if product_id:
        return MemoryJobQueryResponse(items=await list_memory_jobs_by_product(product_id))
    if run_dir:
        return MemoryJobQueryResponse(items=await list_memory_jobs_by_run_dir(run_dir))
    return MemoryJobQueryResponse(items=[])


@app.get("/api/v1/memory/episodes", response_model=list[MemoryEpisodeSummary])
async def list_memory_episodes(
    market: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    product_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[MemoryEpisodeSummary]:
    async with AsyncSessionLocal() as session:
        stmt = select(CountryEpisodeMemory).order_by(CountryEpisodeMemory.created_at.desc()).offset(offset).limit(limit)
        if market:
            stmt = stmt.where(CountryEpisodeMemory.market == market)
        if category:
            stmt = stmt.where(CountryEpisodeMemory.category == category)
        if subcategory:
            stmt = stmt.where(CountryEpisodeMemory.subcategory == subcategory)
        if product_id:
            stmt = stmt.where(CountryEpisodeMemory.product_id == product_id)
        result = await session.execute(stmt)
        return [_episode_row_to_summary(row) for row in result.scalars().all()]


@app.get("/api/v1/memory/patterns", response_model=list[MemoryPatternSummary])
async def list_memory_patterns(
    market: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    pattern_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[MemoryPatternSummary]:
    async with AsyncSessionLocal() as session:
        stmt = select(CountryPatternMemory).order_by(
            CountryPatternMemory.freshness_score.desc(),
            CountryPatternMemory.support_count.desc(),
        ).offset(offset).limit(limit)
        if market:
            stmt = stmt.where(CountryPatternMemory.market == market)
        if category:
            stmt = stmt.where(CountryPatternMemory.category == category)
        if subcategory:
            stmt = stmt.where(CountryPatternMemory.subcategory == subcategory)
        if pattern_type:
            stmt = stmt.where(CountryPatternMemory.pattern_type == pattern_type)
        result = await session.execute(stmt)
        return [_pattern_row_to_summary(row) for row in result.scalars().all()]


@app.get("/api/v1/memory/procedural", response_model=list[ProceduralMemorySummary])
async def list_procedural_memory(
    market: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ProceduralMemorySummary]:
    async with AsyncSessionLocal() as session:
        stmt = select(CountryProceduralMemory).order_by(CountryProceduralMemory.last_updated.desc()).offset(offset).limit(limit)
        if market:
            stmt = stmt.where(CountryProceduralMemory.market == market)
        if category:
            stmt = stmt.where(CountryProceduralMemory.category == category)
        if subcategory:
            stmt = stmt.where(CountryProceduralMemory.subcategory == subcategory)
        result = await session.execute(stmt)
        return [_procedural_row_to_summary(row) for row in result.scalars().all()]


@app.get("/api/v1/memory/markets/{market}", response_model=CountryMemoryOverviewResponse)
async def get_country_memory_overview(market: str) -> CountryMemoryOverviewResponse:
    async with AsyncSessionLocal() as session:
        summary_row = (
            await session.execute(
                select(CountryExpertSummary).where(CountryExpertSummary.market == market).limit(1)
            )
        ).scalar_one_or_none()
        procedural_rows = (
            await session.execute(
                select(CountryProceduralMemory)
                .where(CountryProceduralMemory.market == market)
                .order_by(CountryProceduralMemory.last_updated.desc())
                .limit(3)
            )
        ).scalars().all()
        pattern_rows = (
            await session.execute(
                select(CountryPatternMemory)
                .where(CountryPatternMemory.market == market)
                .order_by(
                    CountryPatternMemory.freshness_score.desc(),
                    CountryPatternMemory.support_count.desc(),
                    CountryPatternMemory.contradiction_count.asc(),
                )
                .limit(5)
            )
        ).scalars().all()
        conflict_rows = (
            await session.execute(
                select(CountryMemoryConflict)
                .where(CountryMemoryConflict.market == market, CountryMemoryConflict.status == "open")
                .order_by(CountryMemoryConflict.created_at.desc())
                .limit(5)
            )
        ).scalars().all()

        if summary_row is None and not procedural_rows and not pattern_rows and not conflict_rows:
            raise HTTPException(status_code=404, detail="market memory overview not found")
        return CountryMemoryOverviewResponse(
            market=market,
            summary={
                "analysis_count": summary_row.analysis_count if summary_row else 0,
                "top_patterns": json.loads(summary_row.top_patterns or "[]") if summary_row else [],
                "risk_summary": summary_row.risk_summary if summary_row else "",
                "procedural_hint_text": summary_row.procedural_hint_text if summary_row else "",
                "category_patterns": json.loads(summary_row.category_patterns or "{}") if summary_row else {},
                "scoped_summaries": json.loads(summary_row.scoped_summaries or "{}") if summary_row else {},
            },
            procedural_layers=[_procedural_row_to_summary(row) for row in procedural_rows],
            top_patterns=[_pattern_row_to_summary(row) for row in pattern_rows],
            open_conflicts=[
                ConflictStatusResponse(
                    id=row.id,
                    market=row.market,
                    pattern_id=row.pattern_id,
                    status=row.status,
                    conflict_reason=row.conflict_reason,
                    conflicting_episode_ids=json.loads(row.conflicting_episode_ids or "[]"),
                )
                for row in conflict_rows
            ],
        )


@app.post("/api/v1/memory/jobs/{job_id}/cancel")
async def api_cancel_memory_job(job_id: str):
    item = await cancel_memory_job(job_id)
    if item is None:
        raise HTTPException(status_code=404, detail="memory job not found")
    return item


@app.post("/api/v1/memory/jobs/{job_id}/requeue")
async def api_requeue_memory_job(job_id: str):
    item = await requeue_memory_job(job_id)
    if item is None:
        raise HTTPException(status_code=404, detail="memory job not found")
    return item


@app.get("/api/v1/memory/conflicts", response_model=list[ConflictStatusResponse])
async def api_list_memory_conflicts(market: str | None = None, status: str | None = Query(default=None)) -> list[ConflictStatusResponse]:
    async with AsyncSessionLocal() as session:
        rows = await list_memory_conflicts(session, market=market, status=status)
        return [
            ConflictStatusResponse(
                id=row.id,
                market=row.market,
                pattern_id=row.pattern_id,
                status=row.status,
                conflict_reason=row.conflict_reason,
                conflicting_episode_ids=json.loads(row.conflicting_episode_ids or "[]"),
            )
            for row in rows
        ]


@app.post("/api/v1/memory/conflicts/{conflict_id}/{action}", response_model=ConflictStatusResponse)
async def api_update_memory_conflict(conflict_id: int, action: str) -> ConflictStatusResponse:
    status_map = {"resolve": "resolved", "ignore": "ignored", "reopen": "open"}
    if action not in status_map:
        raise HTTPException(status_code=400, detail="invalid conflict action")
    async with AsyncSessionLocal() as session:
        row = await update_memory_conflict_status(session, conflict_id=conflict_id, new_status=status_map[action])
        if row is None:
            raise HTTPException(status_code=404, detail="memory conflict not found")
        return ConflictStatusResponse(
            id=row.id,
            market=row.market,
            pattern_id=row.pattern_id,
            status=row.status,
            conflict_reason=row.conflict_reason,
            conflicting_episode_ids=json.loads(row.conflicting_episode_ids or "[]"),
        )


@app.post("/api/v1/validation/suites", response_model=ValidationSuiteSummary)
async def create_validation_suite(request: ValidationSuiteCreateRequest) -> ValidationSuiteSummary:
    suite_id = f"vs_{uuid.uuid4().hex[:12]}"
    suite_dir = Path("output/api_validation_suites") / suite_id
    suite_dir.mkdir(parents=True, exist_ok=True)
    async with AsyncSessionLocal() as session:
        row = ValidationSuiteRun(
            suite_id=suite_id,
            status="queued",
            index_path=request.index_path,
            suite_dir=str(suite_dir),
            config_json=json.dumps(
                {
                    "enable_debate": request.enable_debate,
                    "clusters": request.clusters,
                    "limit": request.limit,
                    "poll_interval": request.poll_interval,
                    "timeout_seconds": request.timeout_seconds,
                    "workflow_timeout_seconds": request.workflow_timeout_seconds,
                },
                ensure_ascii=False,
            ),
        )
        session.add(row)
        await commit_with_retry(session)

    process = subprocess.Popen(
        [sys.executable, "-m", "backend.api.validation_runner", "--suite-id", suite_id],
        cwd=Path(__file__).resolve().parents[2],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one()
        row.process_id = process.pid
        await commit_with_retry(session)
        return _suite_row_to_summary(row)


@app.get("/api/v1/validation/suites", response_model=list[ValidationSuiteSummary])
async def list_validation_suites() -> list[ValidationSuiteSummary]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).order_by(ValidationSuiteRun.created_at.desc()))
        return [_suite_row_to_summary(item) for item in result.scalars().all()]


@app.get("/api/v1/validation/suites/{suite_id}", response_model=ValidationSuiteDetail)
async def get_validation_suite(suite_id: str) -> ValidationSuiteDetail:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
        progress = read_jsonl(Path(row.suite_dir) / "progress.jsonl")
        return _suite_row_to_detail(row, progress)


@app.get("/api/v1/validation/suites/{suite_id}/artifacts", response_model=ValidationSuiteArtifactsResponse)
async def get_validation_suite_artifacts(suite_id: str) -> ValidationSuiteArtifactsResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
        suite_dir = Path(row.suite_dir)
        return ValidationSuiteArtifactsResponse(
            suite_id=suite_id,
            suite_dir=row.suite_dir or "",
            summary=read_json_if_exists(suite_dir / "validation_summary.json", {}),
            summary_markdown=(suite_dir / "validation_summary.md").read_text(encoding="utf-8") if (suite_dir / "validation_summary.md").exists() else "",
            analysis=read_json_if_exists(suite_dir / "validation_analysis.json", {}),
            analysis_markdown=(suite_dir / "validation_analysis.md").read_text(encoding="utf-8") if (suite_dir / "validation_analysis.md").exists() else "",
            progress=read_jsonl(suite_dir / "progress.jsonl"),
        )


@app.get("/api/v1/validation/suites/{suite_id}/progress", response_model=ValidationSuiteProgressResponse)
async def get_validation_suite_progress(suite_id: str) -> ValidationSuiteProgressResponse:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
        suite_dir = Path(row.suite_dir)
        return ValidationSuiteProgressResponse(
            suite_id=suite_id,
            suite_dir=row.suite_dir or "",
            progress=read_jsonl(suite_dir / "progress.jsonl"),
        )


@app.post("/api/v1/validation/suites/{suite_id}/resume", response_model=ValidationSuiteSummary)
async def resume_validation_suite(suite_id: str) -> ValidationSuiteSummary:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
    process = subprocess.Popen(
        [sys.executable, "-m", "backend.api.validation_runner", "--suite-id", suite_id],
        cwd=Path(__file__).resolve().parents[2],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one()
        row.process_id = process.pid
        row.status = "queued"
        row.error_message = ""
        row.finished_at = None
        await commit_with_retry(session)
        return _suite_row_to_summary(row)


@app.post("/api/v1/validation/suites/{suite_id}/cancel", response_model=ValidationSuiteSummary)
async def cancel_validation_suite(suite_id: str) -> ValidationSuiteSummary:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
        if row.process_id:
            try:
                os.killpg(row.process_id, signal.SIGTERM)
            except Exception:
                pass
        row.status = "canceled"
        row.finished_at = datetime.utcnow()
        await commit_with_retry(session)
        return _suite_row_to_summary(row)


@app.get("/api/v1/validation/suites/{suite_id}/analysis")
async def get_validation_suite_analysis(suite_id: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="validation suite not found")
        suite_dir = Path(row.suite_dir)
        return JSONResponse(
            {
                "analysis": read_json_if_exists(suite_dir / "validation_analysis.json", {}),
                "analysis_markdown": (suite_dir / "validation_analysis.md").read_text(encoding="utf-8") if (suite_dir / "validation_analysis.md").exists() else "",
            }
        )


def _workflow_row_to_summary(row: WorkflowRun) -> WorkflowRunSummary:
    return WorkflowRunSummary(
        run_id=row.run_id,
        product_id=row.product_id or "",
        product_title=row.product_title or "",
        status=row.status,
        enable_debate=bool(row.enable_debate),
        run_dir=row.run_dir or "",
        error_message=row.error_message or "",
        output_summary=json.loads(row.output_summary_json or "{}"),
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _workflow_row_to_detail(row: WorkflowRun) -> WorkflowRunDetail:
    return WorkflowRunDetail(
        **_workflow_row_to_summary(row).model_dump(),
        product_input=json.loads(row.product_input_json or "{}"),
    )


def _workflow_status_response(row: WorkflowRun, events: list[WorkflowRunEvent]) -> WorkflowRunStatusResponse:
    completed_steps: list[str] = []
    active_steps: list[str] = []
    failed_steps: list[str] = []
    completed_markets: list[str] = []
    fallback_markets: list[str] = []
    recent_events: list[WorkflowRunEventRecord] = []

    for item in events:
        if item.status == "completed" and item.step_name not in completed_steps:
            completed_steps.append(item.step_name)
        if item.status == "started" and item.step_name not in active_steps:
            active_steps.append(item.step_name)
        if item.status == "failed" and item.step_name not in failed_steps:
            failed_steps.append(item.step_name)
        if item.step_name == "country_expert" and item.market:
            if item.status == "completed" and item.market not in completed_markets:
                completed_markets.append(item.market)
            if item.status == "failed":
                payload = json.loads(item.payload_json or "{}")
                if payload.get("fallback_applied") and item.market not in fallback_markets:
                    fallback_markets.append(item.market)
        recent_events.append(
            WorkflowRunEventRecord(
                step_name=item.step_name,
                status=item.status,
                market=item.market or "",
                message=item.message or "",
                payload=json.loads(item.payload_json or "{}"),
                created_at=item.created_at,
            )
        )

    active_steps = [step for step in active_steps if step not in completed_steps and step not in failed_steps]
    summary = json.loads(row.output_summary_json or "{}")
    return WorkflowRunStatusResponse(
        run_id=row.run_id,
        status=row.status,
        error_message=row.error_message or "",
        started_at=row.started_at,
        finished_at=row.finished_at,
        completed_steps=completed_steps,
        active_steps=active_steps,
        failed_steps=failed_steps,
        completed_markets=completed_markets,
        fallback_markets=fallback_markets,
        summary=summary,
        recent_events=recent_events[-20:],
    )


def _suite_row_to_summary(row: ValidationSuiteRun) -> ValidationSuiteSummary:
    return ValidationSuiteSummary(
        suite_id=row.suite_id,
        status=row.status,
        suite_dir=row.suite_dir or "",
        index_path=row.index_path or "",
        error_message=row.error_message or "",
        output_summary=json.loads(row.output_summary_json or "{}"),
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _suite_row_to_detail(row: ValidationSuiteRun, progress: list[dict]) -> ValidationSuiteDetail:
    return ValidationSuiteDetail(
        **_suite_row_to_summary(row).model_dump(),
        config=json.loads(row.config_json or "{}"),
        progress=progress,
    )


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _episode_row_to_summary(row: CountryEpisodeMemory) -> MemoryEpisodeSummary:
    return MemoryEpisodeSummary(
        id=row.id,
        market=row.market,
        product_id=row.product_id or "",
        platform=row.platform or "",
        category=row.category or "",
        subcategory=row.subcategory or "",
        memory_type=row.memory_type or "",
        statement=row.statement or "",
        confidence=row.confidence or "",
        claim_types=json.loads(row.claim_types or "[]"),
        asset_types=json.loads(row.asset_types or "[]"),
        applicability_scope=json.loads(row.applicability_scope or "{}"),
        evidence_refs=json.loads(row.evidence_refs or "[]"),
        source_run_id=row.source_run_id or "",
        created_at=row.created_at,
    )


def _pattern_row_to_summary(row: CountryPatternMemory) -> MemoryPatternSummary:
    return MemoryPatternSummary(
        id=row.id,
        market=row.market,
        category=row.category or "",
        subcategory=row.subcategory or "",
        pattern_type=row.pattern_type or "",
        scope_key=row.scope_key or "",
        statement=row.statement or "",
        support_episode_ids=json.loads(row.support_episode_ids or "[]"),
        support_count=row.support_count or 0,
        contradiction_count=row.contradiction_count or 0,
        confidence=row.confidence or "",
        freshness_score=row.freshness_score or 0.0,
        last_validated_at=row.last_validated_at,
        last_consolidated_at=row.last_consolidated_at,
    )


def _procedural_row_to_summary(row: CountryProceduralMemory) -> ProceduralMemorySummary:
    return ProceduralMemorySummary(
        id=row.id,
        market=row.market,
        category=row.category or "",
        subcategory=row.subcategory or "",
        checklist=json.loads(row.checklist_json or "[]"),
        preferred_reasoning_order=json.loads(row.preferred_reasoning_order or "[]"),
        high_risk_triggers=json.loads(row.high_risk_triggers or "[]"),
        last_updated=row.last_updated,
    )
