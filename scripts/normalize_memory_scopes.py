from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.models import CountryExpertSummary
from backend.db.session import AsyncSessionLocal, init_db
from backend.memory.scope_normalization import (
    apply_uv_bias_guard,
    infer_canonical_family,
    normalize_scope_dict,
)
from backend.memory.summary_updater import update_summary
from sqlalchemy import select


PATTERN_TO_CANDIDATE_TYPE = {
    "positioning": "positioning_rule",
    "risk": "risk_pattern",
    "content": "content_preference",
    "procedural": "procedural_hint",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Normalize legacy memory scopes and damp UV-overfit residues.")
    parser.add_argument("--db", default="worldseller_run.db", help="SQLite database path")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    stats = {
        "episodes_updated": 0,
        "patterns_updated": 0,
        "procedurals_updated": 0,
    }
    try:
        _normalize_episode_rows(conn, stats)
        _normalize_pattern_rows(conn, stats)
        _normalize_procedural_rows(conn, stats)
        conn.commit()
    finally:
        conn.close()

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    asyncio.run(_refresh_summaries())


def _normalize_episode_rows(conn: sqlite3.Connection, stats: dict[str, int]) -> None:
    rows = conn.execute(
        """
        SELECT id, category, subcategory, memory_type, statement, applicability_scope, reusable, novelty_score
        FROM country_episode_memory
        """
    ).fetchall()
    for row in rows:
        scope = _load_json_object(row["applicability_scope"])
        family = infer_canonical_family(
            explicit_family=scope.get("product_family"),
            subcategory=row["subcategory"],
            statement=row["statement"],
            scope=scope,
        )
        normalized_scope = normalize_scope_dict(
            category=row["category"],
            subcategory=family or row["subcategory"],
            product_family=family,
            scope=scope,
        )
        statement, bias_flags, conditional_only = apply_uv_bias_guard(
            statement=row["statement"],
            candidate_type=row["memory_type"],
            function_tags=list(normalized_scope.get("function_tags") or []),
        )
        if bias_flags:
            existing_flags = normalized_scope.get("bias_flags") or []
            if not isinstance(existing_flags, list):
                existing_flags = []
            normalized_scope["bias_flags"] = sorted({*existing_flags, *bias_flags})
        if conditional_only:
            normalized_scope["conditional_only"] = True

        reusable = int(row["reusable"] or 0)
        novelty_score = float(row["novelty_score"] or 0.0)
        if conditional_only:
            reusable = 0
            novelty_score = min(novelty_score, 0.25)

        new_subcategory = str(normalized_scope.get("subcategory") or row["subcategory"] or "")
        if (
            new_subcategory != (row["subcategory"] or "")
            or statement != row["statement"]
            or normalized_scope != scope
            or reusable != int(row["reusable"] or 0)
            or novelty_score != float(row["novelty_score"] or 0.0)
        ):
            conn.execute(
                """
                UPDATE country_episode_memory
                SET subcategory = ?, statement = ?, applicability_scope = ?, reusable = ?, novelty_score = ?
                WHERE id = ?
                """,
                (
                    new_subcategory or None,
                    statement,
                    json.dumps(normalized_scope, ensure_ascii=False),
                    reusable,
                    novelty_score,
                    row["id"],
                ),
            )
            stats["episodes_updated"] += 1


def _normalize_pattern_rows(conn: sqlite3.Connection, stats: dict[str, int]) -> None:
    rows = conn.execute(
        """
        SELECT id, category, subcategory, pattern_type, scope_key, statement, confidence, freshness_score
        FROM country_pattern_memory
        """
    ).fetchall()
    for row in rows:
        candidate_type = PATTERN_TO_CANDIDATE_TYPE.get(row["pattern_type"], "content_preference")
        family = infer_canonical_family(
            explicit_family=_extract_scope_family(row["scope_key"]),
            subcategory=row["subcategory"],
            statement=row["statement"],
            scope={},
        )
        statement, bias_flags, conditional_only = apply_uv_bias_guard(
            statement=row["statement"],
            candidate_type=candidate_type,
            function_tags=[],
        )
        new_scope_key = _replace_scope_family(row["scope_key"], family)
        new_subcategory = family or row["subcategory"] or ""
        confidence = row["confidence"] or "medium"
        freshness_score = float(row["freshness_score"] or 0.0)
        if conditional_only:
            confidence = "medium"
            freshness_score = min(freshness_score, 0.25)
        if (
            new_scope_key != (row["scope_key"] or "")
            or new_subcategory != (row["subcategory"] or "")
            or statement != row["statement"]
            or confidence != (row["confidence"] or "medium")
            or freshness_score != float(row["freshness_score"] or 0.0)
            or bias_flags
        ):
            conn.execute(
                """
                UPDATE country_pattern_memory
                SET subcategory = ?, scope_key = ?, statement = ?, confidence = ?, freshness_score = ?
                WHERE id = ?
                """,
                (
                    new_subcategory or None,
                    new_scope_key,
                    statement,
                    confidence,
                    freshness_score,
                    row["id"],
                ),
            )
            stats["patterns_updated"] += 1


def _normalize_procedural_rows(conn: sqlite3.Connection, stats: dict[str, int]) -> None:
    rows = conn.execute(
        """
        SELECT id, category, subcategory, checklist_json, preferred_reasoning_order
        FROM country_procedural_memory
        """
    ).fetchall()
    for row in rows:
        checklist = _load_json_list(row["checklist_json"])
        order = _load_json_list(row["preferred_reasoning_order"])
        family = infer_canonical_family(
            explicit_family=None,
            subcategory=row["subcategory"],
            statement=" ".join([*checklist[:2], *order[:2]]),
            scope={},
        )
        new_subcategory = family or row["subcategory"] or ""
        if new_subcategory != (row["subcategory"] or ""):
            conn.execute(
                "UPDATE country_procedural_memory SET subcategory = ? WHERE id = ?",
                (new_subcategory or None, row["id"]),
            )
            stats["procedurals_updated"] += 1


def _extract_scope_family(scope_key: str | None) -> str | None:
    parts = (scope_key or "").split("|")
    if len(parts) >= 4 and parts[3] and parts[3] != "none":
        return parts[3]
    return None


def _replace_scope_family(scope_key: str | None, family: str | None) -> str:
    parts = (scope_key or "").split("|")
    if len(parts) < 8:
        return scope_key or ""
    parts[3] = family or parts[3] or "none"
    return "|".join(parts)


def _load_json_object(value: str | None) -> dict:
    if not value:
        return {}
    try:
        data = json.loads(value)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _load_json_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        data = json.loads(value)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data]


async def _refresh_summaries() -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        markets = sorted({row[0] for row in (await session.execute(select(CountryExpertSummary.market))).all() if row[0]})
    async with AsyncSessionLocal() as session:
        for market in markets:
            summary = (
                await session.execute(
                    select(CountryExpertSummary).where(CountryExpertSummary.market == market)
                )
            ).scalar_one_or_none()
            if summary is not None:
                summary.last_updated = None
            await update_summary(market, session)
            print(f"refreshed {market}")


if __name__ == "__main__":
    main()
