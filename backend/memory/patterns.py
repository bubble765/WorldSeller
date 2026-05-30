"""
Shared helpers for pattern-memory scoring and decay.
"""
from __future__ import annotations

from datetime import datetime


def compute_pattern_base_freshness(*, support_count: int, contradiction_count: int) -> float:
    raw = 0.55 + min(support_count, 8) * 0.06 - min(contradiction_count, 5) * 0.10
    return round(max(0.05, min(raw, 1.0)), 3)


def compute_pattern_decayed_freshness(
    *,
    support_count: int,
    contradiction_count: int,
    last_validated_at: datetime | None,
    now: datetime,
) -> float:
    base = compute_pattern_base_freshness(
        support_count=support_count,
        contradiction_count=contradiction_count,
    )
    if last_validated_at is None:
        age_penalty = 0.18
    else:
        age_days = max((now - last_validated_at).days, 0)
        age_penalty = min((age_days // 7) * 0.03, 0.35)
        if age_days >= 45 and support_count < 2:
            age_penalty += 0.08

    return round(max(0.05, min(base - age_penalty, 1.0)), 3)
