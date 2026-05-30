from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze WorldSeller validation suite outputs.")
    parser.add_argument("suite_dir", help="Path to a validation suite directory")
    args = parser.parse_args()

    suite_dir = Path(args.suite_dir).resolve()
    progress_entries = _load_progress(suite_dir / "progress.jsonl")
    completed_entries = [item for item in progress_entries if item.get("stage") == "completed"]

    run_records: list[dict] = []
    for item in completed_entries:
        run_dir = Path(item["run_dir"])
        memory_status_path = run_dir / "memory_jobs_status.json"
        memory_snapshot_path = run_dir / "memory_market_snapshots.json"
        memory_contexts = _load_memory_contexts(run_dir / "memory_contexts")
        memory_statuses = _load_json(memory_status_path, default=[])
        memory_snapshot = _load_json(memory_snapshot_path, default=[])
        memory_details = _load_memory_detail_records(memory_statuses)
        run_records.append(
            {
                "product_file": item["product_file"],
                "product_title": item.get("product_title", ""),
                "cluster": item.get("cluster", ""),
                "run_dir": str(run_dir),
                "memory_statuses": memory_statuses,
                "memory_snapshot": memory_snapshot,
                "memory_details": memory_details,
                "memory_contexts": memory_contexts,
            }
        )

    summary = _build_analysis_summary(suite_dir=suite_dir, run_records=run_records, progress_entries=progress_entries)
    summary_path = suite_dir / "validation_analysis.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    report_path = suite_dir / "validation_analysis.md"
    report_path.write_text(_render_report(summary), encoding="utf-8")

    print(json.dumps(
        {
            "suite_dir": str(suite_dir),
            "completed_runs": len(run_records),
            "analysis_json": str(summary_path),
            "analysis_md": str(report_path),
        },
        ensure_ascii=False,
        indent=2,
    ))


def _load_progress(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_json(path: Path, *, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _load_memory_detail_records(memory_statuses: list[dict]) -> list[dict]:
    records: list[dict] = []
    for status in memory_statuses:
        detail_path = status.get("decision_summary", {}).get("detail_path", "")
        if not detail_path:
            continue
        path = Path(detail_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        records.append(payload)
    return records


def _load_memory_contexts(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    records: dict[str, dict] = {}
    for item in path.glob("*.json"):
        if item.name.startswith("."):
            continue
        try:
            payload = json.loads(item.read_text(encoding="utf-8"))
        except Exception:
            continue
        market = payload.get("market")
        if market:
            records[market] = payload
    return records


def _build_analysis_summary(*, suite_dir: Path, run_records: list[dict], progress_entries: list[dict]) -> dict:
    market_timelines: dict[str, list[dict]] = {}
    detail_timelines: dict[str, list[dict]] = {}

    for run in run_records:
        for snapshot in run.get("memory_snapshot", []):
            market = snapshot["market"]
            context_meta = (run.get("memory_contexts", {}) or {}).get(market, {})
            market_timelines.setdefault(market, []).append(
                {
                    "product_file": run["product_file"],
                    "product_title": run["product_title"],
                    "cluster": run["cluster"],
                    "run_dir": run["run_dir"],
                    "product_family": context_meta.get("product_family", ""),
                    "function_tags": context_meta.get("function_tags", []),
                    "use_case_tags": context_meta.get("use_case_tags", []),
                    "analysis_count": snapshot.get("summary", {}).get("analysis_count", 0),
                    "top_patterns": snapshot.get("summary", {}).get("top_patterns", []),
                    "risk_summary": snapshot.get("summary", {}).get("risk_summary", ""),
                    "procedural_hint_text": snapshot.get("summary", {}).get("procedural_hint_text", ""),
                    "open_conflict_count": len(snapshot.get("open_conflicts", [])),
                }
            )
        for detail in run.get("memory_details", []):
            market = detail.get("market") or detail.get("memory_context", {}).get("market", "")
            if not market:
                continue
            decision_summary = detail.get("decision_summary", {})
            candidate_records = detail.get("candidate_records", [])
            detail_timelines.setdefault(market, []).append(
                {
                    "product_file": run["product_file"],
                    "cluster": run["cluster"],
                    "decision_summary": decision_summary,
                    "persisted_statements": [
                        item.get("statement", "")
                        for item in candidate_records
                        if (item.get("trace") or {}).get("final_decision") in {"persist_as_episode", "promote_to_pattern_candidate"}
                    ],
                    "trace_only_statements": [
                        item.get("statement", "")
                        for item in candidate_records
                        if (item.get("trace") or {}).get("final_decision") == "trace_only"
                    ],
                }
            )

    latest_stage_by_file: dict[str, dict] = {}
    for item in progress_entries:
        latest_stage_by_file[item["product_file"]] = item

    return {
        "suite_dir": str(suite_dir),
        "completed_runs": len(run_records),
        "progress_overview": [
            {
                "product_file": product_file,
                "stage": item.get("stage", "unknown"),
                "cluster": item.get("cluster", ""),
                "run_dir": item.get("run_dir", ""),
                "error": item.get("error", ""),
            }
            for product_file, item in sorted(latest_stage_by_file.items())
        ],
        "market_timelines": market_timelines,
        "detail_timelines": detail_timelines,
    }


def _render_report(summary: dict) -> str:
    lines: list[str] = []
    lines.append("# Validation Analysis")
    lines.append("")
    lines.append(f"- suite_dir: {summary.get('suite_dir', '')}")
    lines.append(f"- completed_runs: {summary.get('completed_runs', 0)}")
    lines.append("")

    lines.append("## Progress Overview")
    lines.append("")
    for item in summary.get("progress_overview", []):
        lines.append(f"- {item['product_file']} [{item['cluster']}] -> {item['stage']}")
        if item.get("run_dir"):
            lines.append(f"  run_dir: {item['run_dir']}")
        if item.get("error"):
            lines.append(f"  error: {item['error']}")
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
            if item.get("product_family"):
                lines.append(
                    f"  family: {item['product_family']} | function_tags={', '.join(item.get('function_tags', [])) or 'none'} | use_case_tags={', '.join(item.get('use_case_tags', [])) or 'none'}"
                )
            if item.get("top_patterns"):
                lines.append(f"  top_pattern: {item['top_patterns'][0]}")
            if item.get("procedural_hint_text"):
                lines.append(f"  procedural: {item['procedural_hint_text']}")
        lines.append("")

    lines.append("## Decision Details")
    lines.append("")
    for market, items in summary.get("detail_timelines", {}).items():
        lines.append(f"### {market}")
        lines.append("")
        for item in items:
            decision_summary = item.get("decision_summary", {})
            buckets = decision_summary.get("decision_buckets", {})
            lines.append(
                f"- {item['product_file']} [{item['cluster']}] | persisted={buckets.get('persist_as_episode', 0)} | "
                f"pattern_candidates={buckets.get('promote_to_pattern_candidate', 0)} | trace_only={buckets.get('trace_only', 0)}"
            )
            persisted = item.get("persisted_statements", [])
            if persisted:
                lines.append(f"  persisted_example: {persisted[0]}")
            trace_only = item.get("trace_only_statements", [])
            if trace_only:
                lines.append(f"  trace_only_example: {trace_only[0]}")
        lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    main()
