"""
Standalone entrypoint for a single memory job process.
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from backend.memory.jobs import run_memory_job_by_id


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a single WorldSeller memory job.")
    parser.add_argument("--job-id", required=True, help="Memory job id")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    asyncio.run(run_memory_job_by_id(args.job_id))


if __name__ == "__main__":
    main()
