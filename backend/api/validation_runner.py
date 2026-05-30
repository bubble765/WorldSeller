from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from datetime import datetime

from backend.db.models import ValidationSuiteRun
from backend.db.session import AsyncSessionLocal, commit_with_retry, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a validation suite from API.")
    parser.add_argument("--suite-id", required=True)
    return parser.parse_args()


async def run_validation_suite(suite_id: str) -> None:
    await init_db()
    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            return
        row.status = "running"
        row.started_at = datetime.utcnow()
        await commit_with_retry(session)
        config = json.loads(row.config_json or "{}")
        suite_dir = row.suite_dir
        index_path = row.index_path

    command = [
        sys.executable,
        "scripts/run_validation_suite.py",
        "--resume-suite-dir",
        suite_dir,
        "--index",
        index_path,
        "--poll-interval",
        str(config.get("poll_interval", 3.0)),
        "--timeout-seconds",
        str(config.get("timeout_seconds", 1800)),
        "--workflow-timeout-seconds",
        str(config.get("workflow_timeout_seconds", 3600)),
    ]
    if config.get("enable_debate"):
        command.append("--debate")
    if config.get("limit", 0):
        command.extend(["--limit", str(config["limit"])])
    for cluster in config.get("clusters", []):
        command.extend(["--cluster", cluster])

    completed = subprocess.run(command, cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2]), capture_output=True, text=True)
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ValidationSuiteRun).where(ValidationSuiteRun.suite_id == suite_id).limit(1))
        row = result.scalar_one_or_none()
        if row is None:
            return
        if completed.returncode == 0:
            row.status = "completed"
            row.output_summary_json = json.dumps({"stdout": completed.stdout[-2000:]}, ensure_ascii=False)
        else:
            row.status = "failed"
            row.error_message = (completed.stderr or completed.stdout)[-4000:]
        row.finished_at = datetime.utcnow()
        await commit_with_retry(session)


def main() -> None:
    args = _parse_args()
    import asyncio

    asyncio.run(run_validation_suite(args.suite_id))


if __name__ == "__main__":
    main()
