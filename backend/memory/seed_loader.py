"""
Seed memory loader for the new episodic memory table.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import CountryEpisodeMemory
from backend.db.session import commit_with_retry

logger = logging.getLogger(__name__)

MARKETS = ["us", "japan", "france", "germany", "gcc"]

SEED_SOURCE_PREFIXES = {
    "seed_market_research",
    "seed_platform_rules",
    "seed_competitor_analysis",
}

MEMORY_TYPE_MAP = {
    "insight": "audience_preference",
    "risk_pattern": "risk_pattern",
    "positioning": "positioning_rule",
    "positioning_rule": "positioning_rule",
    "audience_preference": "audience_preference",
    "asset_preference": "asset_preference",
    "competition_pattern": "competition_pattern",
    "content_preference": "content_preference",
    "claim_rule": "claim_rule",
    "procedural_hint": "procedural_hint",
    "counterexample": "counterexample",
}


async def _seed_exists(session: AsyncSession, market: str) -> bool:
    result = await session.execute(
        select(CountryEpisodeMemory).where(
            CountryEpisodeMemory.market == market,
            CountryEpisodeMemory.source_run_id == "seed",
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def load_seeds(session: AsyncSession) -> None:
    seed_dir = Path(settings.SEED_MEMORY_DIR)

    for market_key in MARKETS:
        seed_file = seed_dir / f"{market_key}.seed.json"
        if not seed_file.exists():
            logger.warning("Seed file not found: %s", seed_file)
            continue

        data = json.loads(seed_file.read_text(encoding="utf-8"))
        market_name = data.get("market", market_key)

        if await _seed_exists(session, market_name):
            logger.info("[%s] Seed already loaded, skipping.", market_name)
            continue

        raw_seed_items = list(data.get("seed_insights", []))
        raw_seed_items.extend(data.get("seed_risk_patterns", []))

        if not raw_seed_items:
            logger.warning("[%s] No seed items found in %s", market_name, seed_file)
            continue

        records: list[CountryEpisodeMemory] = []
        for item in raw_seed_items:
            raw_type = item.get("memory_type", "insight")
            mapped_type = MEMORY_TYPE_MAP.get(raw_type)
            if mapped_type is None:
                logger.warning("[%s] Unknown seed memory_type=%s, skipping.", market_name, raw_type)
                continue

            evidence_source = item.get("evidence_source", "seed_market_research")
            if evidence_source not in SEED_SOURCE_PREFIXES:
                evidence_source = "seed_market_research"

            records.append(
                CountryEpisodeMemory(
                    market=market_name,
                    product_id=None,
                    platform=None,
                    category=item.get("category", "general"),
                    subcategory=item.get("subcategory"),
                    claim_types="[]",
                    asset_types="[]",
                    memory_type=mapped_type,
                    statement=item["content"],
                    rationale="seed_memory",
                    applicability_scope=json.dumps(
                        {
                            "market": market_name,
                            "category": item.get("category", "general"),
                        },
                        ensure_ascii=False,
                    ),
                    confidence=item.get("confidence", "medium"),
                    novelty_score=1.0,
                    reusable=1,
                    country_specific=1,
                    evidence_refs=json.dumps([evidence_source], ensure_ascii=False),
                    source_run_id="seed",
                )
            )

        if not records:
            logger.warning("[%s] No valid seed records parsed from %s", market_name, seed_file)
            continue

        session.add_all(records)
        await commit_with_retry(session)
        logger.info("[%s] Loaded %d seed episodic memories.", market_name, len(records))

    logger.info("Seed loading complete.")
