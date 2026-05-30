from __future__ import annotations

import json
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    index_path = root / "data" / "products" / "validation" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))

    print(f"Validation set version: {index.get('version', 'unknown')}")
    print(f"Target markets: {', '.join(index.get('target_markets', []))}")
    print("")

    for cluster in index.get("clusters", []):
        print(f"[{cluster['cluster_id']}]")
        print(cluster.get("goal", ""))
        for filename in cluster.get("files", []):
            path = index_path.parent / filename
            data = json.loads(path.read_text(encoding="utf-8"))
            print(f"- {filename}: {data['title']}")
        print("")


if __name__ == "__main__":
    main()
