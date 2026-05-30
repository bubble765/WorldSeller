from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "data" / "products" / "validation" / "index.json"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "validation_runs"
PROGRESS_FILENAME = "progress.jsonl"


@dataclass
class RunResult:
    product_file: str
    product_title: str
    cluster: str
    run_dir: str
    memory_snapshot_path: str
    memory_job_count: int
    memory_statuses: list[dict]
    memory_snapshot: list[dict]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the WorldSeller validation product suite.")
    parser.add_argument("--index", default=str(INDEX_PATH), help="Path to validation index.json")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Directory for suite outputs")
    parser.add_argument("--debate", action="store_true", help="Run with debate enabled")
    parser.add_argument("--poll-interval", type=float, default=3.0, help="Seconds between memory job polls")
    parser.add_argument("--timeout-seconds", type=int, default=900, help="Max wait per product for memory jobs")
    parser.add_argument("--workflow-timeout-seconds", type=int, default=1800, help="Max wait for one product workflow run")
    parser.add_argument("--cluster", action="append", default=[], help="Only run specified cluster_id values")
    parser.add_argument("--limit", type=int, default=0, help="Only run the first N products after filtering")
    parser.add_argument("--resume-suite-dir", default="", help="Resume a previous suite directory")
    parser.add_argument("--require-all-target-markets", action="store_true", help="Fail the product run if country_plans.json does not cover all target_markets")
    args = parser.parse_args()

    index_path = Path(args.index).resolve()
    output_root = Path(args.output_root).resolve()
    suite_dir = Path(args.resume_suite_dir).resolve() if args.resume_suite_dir else output_root / datetime.now().strftime("suite_%Y%m%d_%H%M%S")
    suite_dir.mkdir(parents=True, exist_ok=True)
    progress_path = suite_dir / PROGRESS_FILENAME

    index_data = json.loads(index_path.read_text(encoding="utf-8"))
    product_dir = index_path.parent
    selected_clusters = set(args.cluster)
    existing_progress = _load_progress(progress_path)
    latest_progress = _latest_progress_by_file(existing_progress)
    completed_files = {
        product_file
        for product_file, item in latest_progress.items()
        if item.get("stage") == "completed"
    }

    results: list[RunResult] = []
    scheduled_items: list[tuple[str, str]] = []
    for cluster in index_data.get("clusters", []):
        cluster_id = cluster["cluster_id"]
        if selected_clusters and cluster_id not in selected_clusters:
            continue
        for filename in cluster.get("files", []):
            scheduled_items.append((cluster_id, filename))

    if args.limit > 0:
        scheduled_items = scheduled_items[: args.limit]

    memory_jobs_enabled = _is_truthy_env(os.environ.get("ENABLE_MEMORY_JOBS", "true"))

    for cluster_id, filename in scheduled_items:
        if filename in completed_files:
            print(f"\n=== Skipping completed {filename} ===")
            continue
        product_path = product_dir / filename
        product_data = json.loads(product_path.read_text(encoding="utf-8"))
        last_entry = latest_progress.get(filename, {})
        stage = last_entry.get("stage", "")
        run_dir = last_entry.get("run_dir", "")
        statuses = last_entry.get("memory_statuses", [])
        print(f"\n=== Running {filename} ===")
        try:
            if stage in {"workflow_completed", "memory_completed"} and run_dir:
                print(f"Resuming from stage={stage} run_dir={run_dir}")
            else:
                _append_progress(
                    progress_path,
                    {
                        "timestamp": datetime.utcnow().isoformat(),
                        "stage": "started",
                        "cluster": cluster_id,
                        "product_file": filename,
                        "product_title": product_data["title"],
                    },
                )
                run_dir = _run_single_product(
                    product_path=product_path,
                    enable_debate=args.debate,
                    workflow_timeout_seconds=args.workflow_timeout_seconds,
                )
                _append_progress(
                    progress_path,
                    {
                        "timestamp": datetime.utcnow().isoformat(),
                        "stage": "workflow_completed",
                        "cluster": cluster_id,
                        "product_file": filename,
                        "run_dir": run_dir,
                    },
                )
                stage = "workflow_completed"

            if args.require_all_target_markets:
                _validate_run_market_completeness(
                    run_dir=run_dir,
                    expected_markets=product_data.get("target_markets", []),
                )

            if stage != "memory_completed":
                if not memory_jobs_enabled:
                    statuses = []
                    _append_progress(
                        progress_path,
                        {
                            "timestamp": datetime.utcnow().isoformat(),
                            "stage": "memory_completed",
                            "cluster": cluster_id,
                            "product_file": filename,
                            "run_dir": run_dir,
                            "memory_statuses": statuses,
                        },
                    )
                else:
                    statuses = _wait_for_memory_jobs(
                        run_dir=run_dir,
                        poll_interval=args.poll_interval,
                        timeout_seconds=args.timeout_seconds,
                    )
                    _append_progress(
                        progress_path,
                        {
                            "timestamp": datetime.utcnow().isoformat(),
                            "stage": "memory_completed",
                            "cluster": cluster_id,
                            "product_file": filename,
                            "run_dir": run_dir,
                            "memory_statuses": statuses,
                        },
                    )

            refresh_payload = _refresh_run(run_dir)
            memory_snapshot_path = refresh_payload["memory_market_snapshots_json"]
            memory_snapshot = json.loads(Path(memory_snapshot_path).read_text(encoding="utf-8"))
            results.append(
                RunResult(
                    product_file=filename,
                    product_title=product_data["title"],
                    cluster=cluster_id,
                    run_dir=run_dir,
                    memory_snapshot_path=memory_snapshot_path,
                    memory_job_count=refresh_payload["memory_job_count"],
                    memory_statuses=statuses,
                    memory_snapshot=memory_snapshot,
                )
            )
            _append_progress(
                progress_path,
                {
                    "timestamp": datetime.utcnow().isoformat(),
                    "stage": "completed",
                    "cluster": cluster_id,
                    "product_file": filename,
                    "product_title": product_data["title"],
                    "run_dir": run_dir,
                    "memory_snapshot_path": memory_snapshot_path,
                },
            )
        except Exception as exc:
            _append_progress(
                progress_path,
                {
                    "timestamp": datetime.utcnow().isoformat(),
                    "stage": "failed",
                    "cluster": cluster_id,
                    "product_file": filename,
                    "product_title": product_data["title"],
                    "error": str(exc),
                },
            )
            raise

    results.extend(_load_completed_results(existing_progress=existing_progress, suite_dir=suite_dir))
    results = _dedupe_results(results)
    summary = _build_suite_summary(index_data=index_data, results=results)
    summary_json_path = suite_dir / "validation_summary.json"
    summary_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    report_path = suite_dir / "validation_summary.md"
    report_path.write_text(_build_suite_report(summary), encoding="utf-8")

    print("\n=== Validation Suite Complete ===")
    print(f"Summary JSON : {summary_json_path}")
    print(f"Summary MD   : {report_path}")


def _run_single_product(*, product_path: Path, enable_debate: bool, workflow_timeout_seconds: int) -> str:
    command = [sys.executable, "main.py", str(product_path)]
    if not enable_debate:
        command.append("--no-debate")
    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=workflow_timeout_seconds,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "Single product run failed.\n"
            f"command={' '.join(command)}\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )
    output = completed.stdout
    run_dir = _extract_prefixed_line(output, "Run directory :")
    if not run_dir:
        raise RuntimeError(f"Failed to parse run directory from output:\n{output}")
    return run_dir


def _wait_for_memory_jobs(*, run_dir: str, poll_interval: float, timeout_seconds: int) -> list[dict]:
    deadline = time.time() + timeout_seconds
    last_statuses: list[dict] = []
    while time.time() < deadline:
        last_statuses = _query_memory_jobs(run_dir)
        if last_statuses and all(item["status"] in {"completed", "failed", "canceled"} for item in last_statuses):
            return last_statuses
        time.sleep(poll_interval)
    raise TimeoutError(f"Timed out waiting for memory jobs in {run_dir}")


def _query_memory_jobs(run_dir: str) -> list[dict]:
    command = [sys.executable, "main.py", "--memory-run", run_dir]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout or "[]")


def _refresh_run(run_dir: str) -> dict:
    command = [sys.executable, "main.py", "--refresh-run", run_dir]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def _append_progress(progress_path: Path, payload: dict) -> None:
    with progress_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _load_progress(progress_path: Path) -> list[dict]:
    if not progress_path.exists():
        return []
    items: list[dict] = []
    for line in progress_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))
    return items


def _validate_run_market_completeness(*, run_dir: str, expected_markets: list[str]) -> None:
    expected = {item.strip() for item in expected_markets if item and item.strip()}
    if not expected:
        return
    country_plans_path = Path(run_dir) / "country_plans.json"
    if not country_plans_path.exists():
        raise RuntimeError(f"country_plans.json missing for completeness check: {country_plans_path}")
    country_plans = json.loads(country_plans_path.read_text(encoding="utf-8"))
    actual = {
        str(item.get("market", "")).strip()
        for item in country_plans
        if isinstance(item, dict) and item.get("market")
    }
    missing = sorted(expected - actual)
    if missing:
        raise RuntimeError(
            f"Missing target markets in country_plans.json for run_dir={run_dir}: {', '.join(missing)}; actual={sorted(actual)}"
        )


def _is_truthy_env(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _latest_progress_by_file(progress_entries: list[dict]) -> dict[str, dict]:
    latest_by_file: dict[str, dict] = {}
    for item in progress_entries:
        latest_by_file[item["product_file"]] = item
    return latest_by_file


def _load_completed_results(*, existing_progress: list[dict], suite_dir: Path) -> list[RunResult]:
    latest_by_file = {
        product_file: item
        for product_file, item in _latest_progress_by_file(existing_progress).items()
        if item.get("stage") == "completed"
    }

    results: list[RunResult] = []
    for product_file, item in latest_by_file.items():
        memory_snapshot_path = item.get("memory_snapshot_path", "")
        run_dir = item.get("run_dir", "")
        if not memory_snapshot_path or not Path(memory_snapshot_path).exists():
            continue
        memory_snapshot = json.loads(Path(memory_snapshot_path).read_text(encoding="utf-8"))
        memory_statuses = _query_memory_jobs(run_dir) if run_dir else []
        results.append(
            RunResult(
                product_file=product_file,
                product_title=item.get("product_title", ""),
                cluster=item.get("cluster", ""),
                run_dir=run_dir,
                memory_snapshot_path=memory_snapshot_path,
                memory_job_count=len(memory_statuses),
                memory_statuses=memory_statuses,
                memory_snapshot=memory_snapshot,
            )
        )
    return results


def _dedupe_results(results: list[RunResult]) -> list[RunResult]:
    latest_by_file: dict[str, RunResult] = {}
    for item in results:
        latest_by_file[item.product_file] = item
    return list(latest_by_file.values())


def _extract_prefixed_line(output: str, prefix: str) -> str:
    for line in output.splitlines():
        if line.startswith(prefix):
            return line.split(":", 1)[1].strip()
    return ""


def _build_suite_summary(*, index_data: dict, results: list[RunResult]) -> dict:
    market_timelines: dict[str, list[dict]] = {}
    for result in results:
        for item in result.memory_snapshot:
            market = item["market"]
            market_timelines.setdefault(market, []).append(
                {
                    "product_file": result.product_file,
                    "product_title": result.product_title,
                    "cluster": result.cluster,
                    "run_dir": result.run_dir,
                    "analysis_count": item.get("summary", {}).get("analysis_count", 0),
                    "top_patterns": item.get("summary", {}).get("top_patterns", []),
                    "risk_summary": item.get("summary", {}).get("risk_summary", ""),
                    "procedural_hint_text": item.get("summary", {}).get("procedural_hint_text", ""),
                    "open_conflict_count": len(item.get("open_conflicts", [])),
                }
            )

    return {
        "suite_version": index_data.get("version", "unknown"),
        "target_markets": index_data.get("target_markets", []),
        "run_count": len(results),
        "runs": [
            {
                "product_file": item.product_file,
                "product_title": item.product_title,
                "cluster": item.cluster,
                "run_dir": item.run_dir,
                "memory_snapshot_path": item.memory_snapshot_path,
                "memory_job_count": item.memory_job_count,
                "memory_statuses": item.memory_statuses,
            }
            for item in results
        ],
        "market_timelines": market_timelines,
    }


def _build_suite_report(summary: dict) -> str:
    lines: list[str] = []
    lines.append("# Validation Suite Summary")
    lines.append("")
    lines.append(f"- suite_version: {summary.get('suite_version', 'unknown')}")
    lines.append(f"- target_markets: {', '.join(summary.get('target_markets', []))}")
    lines.append(f"- run_count: {summary.get('run_count', 0)}")
    lines.append("")

    lines.append("## Runs")
    lines.append("")
    for run in summary.get("runs", []):
        statuses = ", ".join(f"{item['market']}={item['status']}" for item in run.get("memory_statuses", []))
        lines.append(f"- {run['product_file']} [{run['cluster']}]")
        lines.append(f"  run_dir: {run['run_dir']}")
        lines.append(f"  memory_jobs: {statuses}")
    lines.append("")

    lines.append("## Market Timelines")
    lines.append("")
    for market, items in summary.get("market_timelines", {}).items():
        lines.append(f"### {market}")
        lines.append("")
        for item in items:
            lines.append(
                f"- {item['product_file']} | analysis_count={item['analysis_count']} | open_conflicts={item['open_conflict_count']}"
            )
            if item.get("top_patterns"):
                lines.append(f"  top_pattern: {item['top_patterns'][0]}")
            if item.get("procedural_hint_text"):
                lines.append(f"  procedural: {item['procedural_hint_text']}")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
