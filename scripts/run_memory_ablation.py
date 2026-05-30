from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX = ROOT / "data" / "products" / "validation" / "index.json"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "experiments"

SPECIFICITY_PATTERNS = [
    r"\bUPF\s*\d+\+?",
    r"\bUV\s*Standard\s*801\b",
    r"\bOEKO-?TEX\b",
    r"\bJIS\b",
    r"\bQ-?MAX\b",
    r"\bBPA\b",
    r"\bLFGB\b",
    r"\bFDA\b",
    r"\b\d+\s*(?:cm|mm|ml|l|oz|°c|次|h|hours?)\b",
    r"\b\d+%\b",
]


@dataclass
class ArmConfig:
    arm_id: str
    enable_memory_retrieval: bool
    enable_memory_jobs: bool
    suite_dir: Path
    database_path: Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run memory ablation on the validation set and generate an experiment report.")
    parser.add_argument("--index", default=str(DEFAULT_INDEX), help="Path to validation index.json")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Root directory for experiment outputs")
    parser.add_argument("--experiment-dir", default="", help="Use an existing experiment directory instead of creating a new one")
    parser.add_argument("--debate", action="store_true", help="Run with debate enabled")
    parser.add_argument("--poll-interval", type=float, default=3.0)
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--workflow-timeout-seconds", type=int, default=3600)
    parser.add_argument("--cluster", action="append", default=[], help="Only run specified cluster_id values")
    parser.add_argument("--limit", type=int, default=0, help="Only run the first N products after filtering")
    parser.add_argument("--skip-run", action="store_true", help="Skip suite execution and only build the report from existing outputs")
    args = parser.parse_args()

    index_path = Path(args.index).resolve()
    output_root = Path(args.output_root).resolve()
    experiment_dir = (
        Path(args.experiment_dir).resolve()
        if args.experiment_dir
        else output_root / f"memory_ablation_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    experiment_dir.mkdir(parents=True, exist_ok=True)

    index_data = json.loads(index_path.read_text(encoding="utf-8"))
    cluster_order = _build_cluster_order(index_data=index_data, selected_clusters=set(args.cluster), limit=args.limit)
    arm_configs = [
        ArmConfig(
            arm_id="baseline_no_memory",
            enable_memory_retrieval=False,
            enable_memory_jobs=False,
            suite_dir=experiment_dir / "baseline_no_memory_suite",
            database_path=experiment_dir / "baseline_no_memory.db",
        ),
        ArmConfig(
            arm_id="memory_on",
            enable_memory_retrieval=True,
            enable_memory_jobs=True,
            suite_dir=experiment_dir / "memory_on_suite",
            database_path=experiment_dir / "memory_on.db",
        ),
    ]

    if not args.skip_run:
        for arm in arm_configs:
            _run_arm(
                arm=arm,
                index_path=index_path,
                enable_debate=args.debate,
                poll_interval=args.poll_interval,
                timeout_seconds=args.timeout_seconds,
                workflow_timeout_seconds=args.workflow_timeout_seconds,
                clusters=args.cluster,
                limit=args.limit,
            )

    arm_reports = {
        arm.arm_id: _collect_arm_report(
            suite_dir=arm.suite_dir,
            arm=arm,
            cluster_order=cluster_order,
        )
        for arm in arm_configs
    }
    integrity = _check_report_integrity(
        baseline=arm_reports["baseline_no_memory"],
        memory_on=arm_reports["memory_on"],
    )
    comparison = _compare_arms(
        baseline=arm_reports["baseline_no_memory"],
        memory_on=arm_reports["memory_on"],
        cluster_order=cluster_order,
    )
    report = {
        "experiment_dir": str(experiment_dir),
        "generated_at": datetime.utcnow().isoformat(),
        "index_path": str(index_path),
        "arms": arm_reports,
        "integrity": integrity,
        "comparison": comparison,
    }

    json_path = experiment_dir / "memory_ablation_report.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path = experiment_dir / "memory_ablation_report.md"
    md_path.write_text(_render_markdown(report), encoding="utf-8")

    print(
        json.dumps(
            {
                "experiment_dir": str(experiment_dir),
                "report_json": str(json_path),
                "report_md": str(md_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _run_arm(
    *,
    arm: ArmConfig,
    index_path: Path,
    enable_debate: bool,
    poll_interval: float,
    timeout_seconds: int,
    workflow_timeout_seconds: int,
    clusters: list[str],
    limit: int,
) -> None:
    arm.suite_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{arm.database_path.as_posix()}"
    env["ENABLE_MEMORY_RETRIEVAL"] = "true" if arm.enable_memory_retrieval else "false"
    env["ENABLE_MEMORY_JOBS"] = "true" if arm.enable_memory_jobs else "false"

    command = [
        sys.executable,
        "scripts/run_validation_suite.py",
        "--resume-suite-dir",
        str(arm.suite_dir),
        "--index",
        str(index_path),
        "--poll-interval",
        str(poll_interval),
        "--timeout-seconds",
        str(timeout_seconds),
        "--workflow-timeout-seconds",
        str(workflow_timeout_seconds),
        "--require-all-target-markets",
    ]
    if enable_debate:
        command.append("--debate")
    if limit > 0:
        command.extend(["--limit", str(limit)])
    for cluster in clusters:
        command.extend(["--cluster", cluster])

    completed = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(
            f"arm={arm.arm_id} validation suite failed\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )

    analyze_command = [
        sys.executable,
        "scripts/analyze_validation_results.py",
        str(arm.suite_dir),
    ]
    analyze_completed = subprocess.run(analyze_command, cwd=ROOT, env=env, capture_output=True, text=True)
    if analyze_completed.returncode != 0:
        raise RuntimeError(
            f"arm={arm.arm_id} analysis failed\n"
            f"stdout:\n{analyze_completed.stdout}\n"
            f"stderr:\n{analyze_completed.stderr}"
        )


def _collect_arm_report(*, suite_dir: Path, arm: ArmConfig, cluster_order: dict[str, list[str]]) -> dict:
    progress_entries = _load_progress(suite_dir / "progress.jsonl")
    latest_by_file = _latest_by_file(progress_entries)
    completed_items = [
        item
        for item in latest_by_file.values()
        if item.get("stage") == "completed" and item.get("run_dir")
    ]

    run_records: list[dict] = []
    for item in sorted(completed_items, key=lambda row: row["product_file"]):
        run_dir = Path(item["run_dir"])
        plans = json.loads((run_dir / "country_plans.json").read_text(encoding="utf-8"))
        memory_statuses = _load_json(run_dir / "memory_jobs_status.json", default=[])
        memory_snapshot = _load_json(run_dir / "memory_market_snapshots.json", default=[])
        memory_contexts = _load_memory_contexts(run_dir / "memory_contexts")
        run_records.append(
            _build_run_record(
                product_file=item["product_file"],
                cluster=item.get("cluster", ""),
                run_dir=run_dir,
                plans=plans,
                memory_statuses=memory_statuses,
                memory_snapshot=memory_snapshot,
                memory_contexts=memory_contexts,
            )
        )

    return {
        "arm_id": arm.arm_id,
        "suite_dir": str(suite_dir),
        "database_path": str(arm.database_path),
        "enable_memory_retrieval": arm.enable_memory_retrieval,
        "enable_memory_jobs": arm.enable_memory_jobs,
        "completed_runs": len(run_records),
        "run_records": run_records,
        "summary": _summarize_arm(run_records=run_records, cluster_order=cluster_order),
    }


def _build_run_record(
    *,
    product_file: str,
    cluster: str,
    run_dir: Path,
    plans: list[dict],
    memory_statuses: list[dict],
    memory_snapshot: list[dict],
    memory_contexts: dict[str, dict],
) -> dict:
    plan_metrics: list[dict] = []
    plan_text_by_market: dict[str, str] = {}
    for plan in plans:
        market = plan["market"]
        text_blob = _build_plan_text_blob(plan)
        plan_text_by_market[market] = text_blob
        plan_metrics.append(
            {
                "market": market,
                "market_fit_score": plan.get("market_fit_score", 0),
                "evidence_count": len(plan.get("evidence", [])),
                "risk_count": len(plan.get("cultural_risks", [])),
                "asset_change_count": len(plan.get("required_asset_changes", [])),
                "product_adjustment_count": len(plan.get("product_adjustment_suggestions", [])),
                "selling_point_count": len(plan.get("top_selling_points", [])),
                "ad_keyword_count": len(plan.get("ad_keywords", [])),
                "localized_keyword_count": len(((plan.get("localized_market_assets") or {}).get("ad_keywords_local") or [])),
                "specificity_signal_count": _count_specificity_signals(text_blob),
                "memory_context": memory_contexts.get(market, {}),
                "product_family": (memory_contexts.get(market, {}) or {}).get("product_family", ""),
                "function_tags": (memory_contexts.get(market, {}) or {}).get("function_tags", []),
                "use_case_tags": (memory_contexts.get(market, {}) or {}).get("use_case_tags", []),
                "memory_snapshot_summary": _find_snapshot_summary(memory_snapshot, market),
            }
        )

    pair_similarity = None
    if "Japan" in plan_text_by_market and "Germany" in plan_text_by_market:
        pair_similarity = _text_similarity(plan_text_by_market["Japan"], plan_text_by_market["Germany"])

    return {
        "product_file": product_file,
        "cluster": cluster,
        "run_dir": str(run_dir),
        "plan_metrics": plan_metrics,
        "memory_statuses": memory_statuses,
        "pair_similarity_japan_germany": pair_similarity,
    }


def _summarize_arm(*, run_records: list[dict], cluster_order: dict[str, list[str]]) -> dict:
    all_plan_metrics = [
        metric
        for record in run_records
        for metric in record.get("plan_metrics", [])
    ]
    specificity_values = [item["specificity_signal_count"] for item in all_plan_metrics]
    pair_similarity_values = [
        item["pair_similarity_japan_germany"]
        for item in run_records
        if item.get("pair_similarity_japan_germany") is not None
    ]
    memory_context_hits = [
        1
        for item in all_plan_metrics
        if (item.get("memory_context", {}) or {}).get("markdown_chars", 0) > 0
    ]
    pattern_hits = [
        (item.get("memory_context", {}) or {}).get("pattern_card_count", 0)
        for item in all_plan_metrics
    ]
    episodic_hits = [
        (item.get("memory_context", {}) or {}).get("episodic_card_count", 0)
        for item in all_plan_metrics
    ]
    analysis_counts = [
        ((item.get("memory_snapshot_summary") or {}).get("analysis_count", 0))
        for item in all_plan_metrics
    ]

    persistence_totals = {
        "candidate_count": 0,
        "persist_as_episode": 0,
        "trace_only": 0,
        "discard": 0,
    }
    for record in run_records:
        for status in record.get("memory_statuses", []):
            decision_summary = status.get("decision_summary", {})
            persistence_totals["candidate_count"] += decision_summary.get("candidate_count", 0)
            buckets = decision_summary.get("decision_buckets", {})
            persistence_totals["persist_as_episode"] += buckets.get("persist_as_episode", 0)
            persistence_totals["trace_only"] += buckets.get("trace_only", 0)
            persistence_totals["discard"] += buckets.get("discard", 0)

    cluster_market_trajectories: dict[str, dict[str, list[dict]]] = {}
    for cluster_id, product_files in cluster_order.items():
        cluster_records = {
            record["product_file"]: record
            for record in run_records
            if record.get("cluster") == cluster_id
        }
        market_map: dict[str, list[dict]] = {}
        for product_file in product_files:
            record = cluster_records.get(product_file)
            if not record:
                continue
            for metric in record.get("plan_metrics", []):
                market_map.setdefault(metric["market"], []).append(
                    {
                        "product_file": product_file,
                        "product_family": metric.get("product_family", ""),
                        "function_tags": metric.get("function_tags", []),
                        "use_case_tags": metric.get("use_case_tags", []),
                        "analysis_count": (metric.get("memory_snapshot_summary") or {}).get("analysis_count", 0),
                        "specificity_signal_count": metric.get("specificity_signal_count", 0),
                        "memory_markdown_chars": (metric.get("memory_context", {}) or {}).get("markdown_chars", 0),
                    }
                )
        cluster_market_trajectories[cluster_id] = market_map

    return {
        "avg_specificity_signal_count": _safe_mean(specificity_values),
        "avg_pair_similarity_japan_germany": _safe_mean(pair_similarity_values),
        "memory_context_hit_rate": (sum(memory_context_hits) / len(all_plan_metrics)) if all_plan_metrics else 0.0,
        "avg_pattern_card_count": _safe_mean(pattern_hits),
        "avg_episodic_card_count": _safe_mean(episodic_hits),
        "avg_analysis_count": _safe_mean(analysis_counts),
        "persistence_totals": persistence_totals,
        "cluster_market_trajectories": cluster_market_trajectories,
    }


def _compare_arms(*, baseline: dict, memory_on: dict, cluster_order: dict[str, list[str]]) -> dict:
    baseline_map = {
        record["product_file"]: record
        for record in baseline.get("run_records", [])
    }
    memory_map = {
        record["product_file"]: record
        for record in memory_on.get("run_records", [])
    }

    per_product: list[dict] = []
    carryover_diffs: list[dict] = []
    for cluster_id, product_files in cluster_order.items():
        for position, product_file in enumerate(product_files, start=1):
            base_record = baseline_map.get(product_file)
            mem_record = memory_map.get(product_file)
            if base_record is None or mem_record is None:
                continue
            row = _compare_product_records(
                product_file=product_file,
                cluster=cluster_id,
                position=position,
                baseline_record=base_record,
                memory_record=mem_record,
            )
            per_product.append(row)
            if position > 1:
                carryover_diffs.append(row)

    baseline_summary = baseline.get("summary", {})
    memory_summary = memory_on.get("summary", {})

    return {
        "per_product": per_product,
        "aggregate": {
            "baseline_avg_specificity_signal_count": baseline_summary.get("avg_specificity_signal_count", 0.0),
            "memory_avg_specificity_signal_count": memory_summary.get("avg_specificity_signal_count", 0.0),
            "specificity_delta": memory_summary.get("avg_specificity_signal_count", 0.0) - baseline_summary.get("avg_specificity_signal_count", 0.0),
            "baseline_avg_pair_similarity": baseline_summary.get("avg_pair_similarity_japan_germany", 0.0),
            "memory_avg_pair_similarity": memory_summary.get("avg_pair_similarity_japan_germany", 0.0),
            "pair_similarity_delta": memory_summary.get("avg_pair_similarity_japan_germany", 0.0) - baseline_summary.get("avg_pair_similarity_japan_germany", 0.0),
            "memory_context_hit_rate": memory_summary.get("memory_context_hit_rate", 0.0),
            "avg_analysis_count": memory_summary.get("avg_analysis_count", 0.0),
            "carryover_avg_specificity_delta": _safe_mean([
                item["avg_specificity_delta"] for item in carryover_diffs
            ]),
            "carryover_avg_pair_similarity_delta": _safe_mean([
                item["pair_similarity_delta"] for item in carryover_diffs
                if item["pair_similarity_delta"] is not None
            ]),
            "carryover_products_with_memory_context": sum(
                1 for item in carryover_diffs if item.get("memory_context_markets")
            ),
        },
    }


def _check_report_integrity(*, baseline: dict, memory_on: dict) -> dict:
    baseline_map = {
        record["product_file"]: sorted(item["market"] for item in record.get("plan_metrics", []))
        for record in baseline.get("run_records", [])
    }
    memory_map = {
        record["product_file"]: sorted(item["market"] for item in record.get("plan_metrics", []))
        for record in memory_on.get("run_records", [])
    }
    issues: list[dict] = []
    for product_file in sorted(set(baseline_map) | set(memory_map)):
        baseline_markets = baseline_map.get(product_file, [])
        memory_markets = memory_map.get(product_file, [])
        if baseline_markets != memory_markets:
            issues.append(
                {
                    "product_file": product_file,
                    "baseline_markets": baseline_markets,
                    "memory_markets": memory_markets,
                    "issue": "market_coverage_mismatch",
                }
            )
    return {
        "valid": not issues,
        "issues": issues,
    }


def _compare_product_records(
    *,
    product_file: str,
    cluster: str,
    position: int,
    baseline_record: dict,
    memory_record: dict,
) -> dict:
    baseline_metrics = {item["market"]: item for item in baseline_record.get("plan_metrics", [])}
    memory_metrics = {item["market"]: item for item in memory_record.get("plan_metrics", [])}
    markets = sorted(set(baseline_metrics) | set(memory_metrics))

    per_market: list[dict] = []
    specificity_deltas: list[int] = []
    memory_context_markets: list[str] = []
    for market in markets:
        base_item = baseline_metrics.get(market, {})
        mem_item = memory_metrics.get(market, {})
        delta = mem_item.get("specificity_signal_count", 0) - base_item.get("specificity_signal_count", 0)
        specificity_deltas.append(delta)
        memory_chars = (mem_item.get("memory_context", {}) or {}).get("markdown_chars", 0)
        if memory_chars > 0:
            memory_context_markets.append(market)
        per_market.append(
            {
                "market": market,
                "product_family": mem_item.get("product_family", "") or base_item.get("product_family", ""),
                "function_tags": mem_item.get("function_tags", []) or base_item.get("function_tags", []),
                "use_case_tags": mem_item.get("use_case_tags", []) or base_item.get("use_case_tags", []),
                "baseline_specificity_signal_count": base_item.get("specificity_signal_count", 0),
                "memory_specificity_signal_count": mem_item.get("specificity_signal_count", 0),
                "specificity_delta": delta,
                "baseline_market_fit_score": base_item.get("market_fit_score", 0),
                "memory_market_fit_score": mem_item.get("market_fit_score", 0),
                "memory_context_markdown_chars": memory_chars,
                "memory_pattern_card_count": (mem_item.get("memory_context", {}) or {}).get("pattern_card_count", 0),
                "memory_episodic_card_count": (mem_item.get("memory_context", {}) or {}).get("episodic_card_count", 0),
                "analysis_count": (mem_item.get("memory_snapshot_summary") or {}).get("analysis_count", 0),
            }
        )

    base_similarity = baseline_record.get("pair_similarity_japan_germany")
    mem_similarity = memory_record.get("pair_similarity_japan_germany")
    pair_similarity_delta = None
    if base_similarity is not None and mem_similarity is not None:
        pair_similarity_delta = mem_similarity - base_similarity

    return {
        "product_file": product_file,
        "cluster": cluster,
        "position_in_cluster": position,
        "per_market": per_market,
        "avg_specificity_delta": _safe_mean(specificity_deltas),
        "baseline_pair_similarity": base_similarity,
        "memory_pair_similarity": mem_similarity,
        "pair_similarity_delta": pair_similarity_delta,
        "memory_context_markets": memory_context_markets,
    }


def _render_markdown(report: dict) -> str:
    lines: list[str] = []
    comparison = report["comparison"]["aggregate"]
    integrity = report.get("integrity", {"valid": True, "issues": []})
    lines.append("# Memory Ablation Report")
    lines.append("")
    lines.append(f"- experiment_dir: {report['experiment_dir']}")
    lines.append(f"- generated_at: {report['generated_at']}")
    lines.append("")
    lines.append("## Integrity")
    lines.append("")
    lines.append(f"- valid: {integrity.get('valid', True)}")
    for issue in integrity.get("issues", []):
        lines.append(
            f"- {issue['product_file']}: {issue['issue']} | baseline={issue['baseline_markets']} | memory={issue['memory_markets']}"
        )
    lines.append("")
    lines.append("## 结论摘要")
    lines.append("")
    lines.append(f"- baseline 平均 specificity_signal_count: {comparison['baseline_avg_specificity_signal_count']:.2f}")
    lines.append(f"- memory-on 平均 specificity_signal_count: {comparison['memory_avg_specificity_signal_count']:.2f}")
    lines.append(f"- specificity delta: {comparison['specificity_delta']:.2f}")
    lines.append(f"- baseline Japan/Germany 平均相似度: {comparison['baseline_avg_pair_similarity']:.3f}")
    lines.append(f"- memory-on Japan/Germany 平均相似度: {comparison['memory_avg_pair_similarity']:.3f}")
    lines.append(f"- pair similarity delta: {comparison['pair_similarity_delta']:.3f}")
    lines.append(f"- memory context hit rate: {comparison['memory_context_hit_rate']:.2%}")
    lines.append(f"- memory-on 平均 analysis_count: {comparison['avg_analysis_count']:.2f}")
    lines.append(f"- carryover 平均 specificity delta: {comparison['carryover_avg_specificity_delta']:.2f}")
    lines.append(f"- carryover 平均相似度 delta: {comparison['carryover_avg_pair_similarity_delta']:.3f}")
    lines.append("")

    for arm_id, arm_report in report["arms"].items():
        summary = arm_report["summary"]
        lines.append(f"## Arm: {arm_id}")
        lines.append("")
        lines.append(f"- completed_runs: {arm_report['completed_runs']}")
        lines.append(f"- avg_specificity_signal_count: {summary['avg_specificity_signal_count']:.2f}")
        lines.append(f"- avg_pair_similarity_japan_germany: {summary['avg_pair_similarity_japan_germany']:.3f}")
        lines.append(f"- memory_context_hit_rate: {summary['memory_context_hit_rate']:.2%}")
        lines.append(f"- avg_pattern_card_count: {summary['avg_pattern_card_count']:.2f}")
        lines.append(f"- avg_episodic_card_count: {summary['avg_episodic_card_count']:.2f}")
        lines.append(f"- avg_analysis_count: {summary['avg_analysis_count']:.2f}")
        persistence = summary["persistence_totals"]
        lines.append(
            f"- persistence_totals: candidates={persistence['candidate_count']}, "
            f"persisted={persistence['persist_as_episode']}, trace_only={persistence['trace_only']}, discard={persistence['discard']}"
        )
        lines.append("")
        lines.append("### Cluster Trajectories")
        lines.append("")
        for cluster_id, market_map in summary["cluster_market_trajectories"].items():
            lines.append(f"- {cluster_id}")
            for market, points in market_map.items():
                trajectory = " -> ".join(
                    f"{item['product_file']}[family={item.get('product_family') or 'n/a'}, analysis={item['analysis_count']}, specificity={item['specificity_signal_count']}, memory_chars={item['memory_markdown_chars']}]"
                    for item in points
                )
                lines.append(f"  {market}: {trajectory}")
        lines.append("")

    lines.append("## Per Product Comparison")
    lines.append("")
    for item in report["comparison"]["per_product"]:
        lines.append(
            f"- {item['product_file']} [{item['cluster']}] pos={item['position_in_cluster']} | "
            f"avg_specificity_delta={item['avg_specificity_delta']:.2f} | "
            f"pair_similarity_delta={item['pair_similarity_delta'] if item['pair_similarity_delta'] is not None else 'n/a'} | "
            f"memory_context_markets={', '.join(item['memory_context_markets']) or 'none'}"
        )
        for market_row in item["per_market"]:
            lines.append(
                f"  {market_row['market']}[{market_row.get('product_family') or 'n/a'}]: baseline_spec={market_row['baseline_specificity_signal_count']} -> "
                f"memory_spec={market_row['memory_specificity_signal_count']} | "
                f"memory_chars={market_row['memory_context_markdown_chars']} | "
                f"pattern_cards={market_row['memory_pattern_card_count']} | "
                f"episodic_cards={market_row['memory_episodic_card_count']} | "
                f"analysis_count={market_row['analysis_count']}"
            )
            if market_row.get("function_tags") or market_row.get("use_case_tags"):
                lines.append(
                    f"    tags: fn={', '.join(market_row.get('function_tags', [])) or 'none'} | use={', '.join(market_row.get('use_case_tags', [])) or 'none'}"
                )
        lines.append("")

    return "\n".join(lines)


def _load_progress(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _latest_by_file(entries: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for item in entries:
        latest[item["product_file"]] = item
    return latest


def _load_json(path: Path, *, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _load_memory_contexts(path: Path) -> dict[str, dict]:
    contexts: dict[str, dict] = {}
    if not path.exists():
        return contexts
    for item in path.glob("*.json"):
        payload = json.loads(item.read_text(encoding="utf-8"))
        market = payload.get("market", "")
        if market:
            contexts[market] = payload
    return contexts


def _find_snapshot_summary(memory_snapshot: list[dict], market: str) -> dict:
    for item in memory_snapshot:
        if item.get("market") == market:
            return item.get("summary", {})
    return {}


def _build_cluster_order(*, index_data: dict, selected_clusters: set[str], limit: int) -> dict[str, list[str]]:
    scheduled: list[tuple[str, str]] = []
    for cluster in index_data.get("clusters", []):
        cluster_id = cluster["cluster_id"]
        if selected_clusters and cluster_id not in selected_clusters:
            continue
        for filename in cluster.get("files", []):
            scheduled.append((cluster_id, filename))
    if limit > 0:
        scheduled = scheduled[:limit]
    cluster_order: dict[str, list[str]] = {}
    for cluster_id, filename in scheduled:
        cluster_order.setdefault(cluster_id, []).append(filename)
    return cluster_order


def _build_plan_text_blob(plan: dict) -> str:
    risks = " ".join(item.get("description", "") for item in plan.get("cultural_risks", []))
    content = [
        plan.get("primary_positioning", ""),
        plan.get("target_customer", ""),
        " ".join(plan.get("top_selling_points", [])),
        " ".join(plan.get("required_asset_changes", [])),
        " ".join(plan.get("product_adjustment_suggestions", [])),
        risks,
        plan.get("listing_title", ""),
        " ".join(plan.get("listing_bullets", [])),
        " ".join(plan.get("ad_keywords", [])),
    ]
    return "\n".join(part for part in content if part)


def _count_specificity_signals(text: str) -> int:
    count = 0
    for pattern in SPECIFICITY_PATTERNS:
        count += len(re.findall(pattern, text, flags=re.IGNORECASE))
    return count


def _tokenize(text: str) -> set[str]:
    normalized = re.sub(r"\s+", "", text.lower())
    if not normalized:
        return set()
    tokens: set[str] = set()
    for idx in range(len(normalized) - 1):
        tokens.add(normalized[idx : idx + 2])
    return tokens


def _text_similarity(text_a: str, text_b: str) -> float:
    tokens_a = _tokenize(text_a)
    tokens_b = _tokenize(text_b)
    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _safe_mean(values: list[int | float]) -> float:
    if not values:
        return 0.0
    return float(mean(values))


if __name__ == "__main__":
    main()
