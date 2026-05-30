from __future__ import annotations

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import WorkflowRun, WorkflowRunEvent
from backend.db.session import commit_with_retry


async def append_workflow_event(
    session: AsyncSession | None,
    *,
    run_id: str,
    step_name: str,
    status: str,
    message: str = "",
    market: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    if session is None or not run_id:
        return
    session.add(
        WorkflowRunEvent(
            run_id=run_id,
            step_name=step_name,
            status=status,
            market=market,
            message=message,
            payload_json=json.dumps(payload or {}, ensure_ascii=False),
        )
    )
    await commit_with_retry(session)


async def update_workflow_run_summary(
    session: AsyncSession | None,
    *,
    run_id: str,
    summary: dict[str, Any],
) -> None:
    if session is None or not run_id:
        return
    from sqlalchemy import select

    result = await session.execute(
        select(WorkflowRun).where(WorkflowRun.run_id == run_id).limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return
    existing_summary = json.loads(row.output_summary_json or "{}")
    existing_summary.update(summary)
    row.output_summary_json = json.dumps(existing_summary, ensure_ascii=False)
    await commit_with_retry(session)
