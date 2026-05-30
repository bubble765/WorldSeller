from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Show validation suite progress from progress.jsonl")
    parser.add_argument("suite_dir", help="Path to a validation suite directory")
    args = parser.parse_args()

    suite_dir = Path(args.suite_dir).resolve()
    progress_path = suite_dir / "progress.jsonl"
    if not progress_path.exists():
        raise SystemExit(f"progress file not found: {progress_path}")

    entries = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    latest_by_file: dict[str, dict] = {}
    for item in entries:
        latest_by_file[item["product_file"]] = item

    print(f"Suite dir: {suite_dir}")
    print(f"Entries  : {len(entries)}")
    print("")
    for product_file, item in latest_by_file.items():
        stage = item.get("stage", "unknown")
        cluster = item.get("cluster", "")
        print(f"- {product_file} [{cluster}] -> {stage}")
        if item.get("run_dir"):
            print(f"  run_dir: {item['run_dir']}")
        if item.get("error"):
            print(f"  error: {item['error']}")


if __name__ == "__main__":
    main()
