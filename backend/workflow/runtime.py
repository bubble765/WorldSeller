from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class WorkflowRuntimeContext:
    session: AsyncSession | None
    chroma_client: object | None
    run_dir: Path | None


_RUNTIME_CONTEXTS: dict[str, WorkflowRuntimeContext] = {}
_DEFAULT_RUNTIME_KEY = "__default__"


def _runtime_key(run_id: str) -> str:
    return run_id or _DEFAULT_RUNTIME_KEY


def register_workflow_runtime(
    *,
    run_id: str,
    session: AsyncSession | None,
    chroma_client: object | None,
    run_dir: Path | None,
) -> None:
    _RUNTIME_CONTEXTS[_runtime_key(run_id)] = WorkflowRuntimeContext(
        session=session,
        chroma_client=chroma_client,
        run_dir=run_dir,
    )


def get_workflow_runtime(run_id: str) -> WorkflowRuntimeContext:
    context = _RUNTIME_CONTEXTS.get(_runtime_key(run_id))
    if context is None:
        raise RuntimeError(f"Workflow runtime context missing for run_id={run_id}")
    return context


def clear_workflow_runtime(run_id: str) -> None:
    _RUNTIME_CONTEXTS.pop(_runtime_key(run_id), None)
