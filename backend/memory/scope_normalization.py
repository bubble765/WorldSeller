from __future__ import annotations

import re
from typing import Any

from backend.utils.product_facets import canonicalize_product_family, infer_signature_from_text


UV_MARKERS = (
    "uv",
    "upf",
    "spf",
    "防晒",
    "紫外线",
    "uv cut",
    "sun protection",
    "sun-protection",
    "sun protect",
    "日焼け",
)

CANONICAL_FAMILY_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("pants", ("长裤", "牛仔裤", "西裤", "休闲裤", "裤子", "jeans", "denim pants", "pants", "trousers", "slacks")),
    ("shorts", ("短裤", "热裤", "shorts", "bike shorts", "running shorts")),
    ("outerwear", ("开衫", "外套", "夹克", "风衣", "防晒衣", "cardigan", "jacket", "hoodie", "parka", "coat", "windbreaker")),
    ("top", ("短袖", "长袖", "t恤", "上衣", "背心", "shirt", "t-shirt", "tee", "top", "tank", "compression", "base layer")),
    ("footwear", ("鞋", "皮鞋", "运动鞋", "靴", "凉鞋", "slipper", "shoe", "shoes", "sneaker", "sneakers", "boot", "boots", "sandal", "sandals")),
    ("socks", ("袜", "短袜", "长袜", "sock", "socks")),
    ("gloves", ("手套", "glove", "gloves", "mittens")),
    ("headwear", ("帽", "cap", "hat", "visor", "bucket hat", "beanie")),
    ("underwear", ("内裤", "内衣", "文胸", "bra", "brief", "briefs", "boxer", "boxers", "panties", "underwear")),
    ("scarf", ("围巾", "scarf", "shawl", "muffler")),
]


def normalize_family_label(value: str | None) -> str | None:
    canonical_value = canonicalize_product_family(_compact_text(value).lower())
    text = canonical_value or ""
    if not text:
        return None
    if "短裤" in text or "shorts" in text:
        return "shorts"
    if any(marker in text for marker in ["牛仔裤", "长裤", "裤子", "jeans", "denim pants", "pants", "trousers", "slacks"]):
        return "pants"
    for family, markers in CANONICAL_FAMILY_PATTERNS:
        if any(marker in text for marker in markers):
            return family
    if text in {
        "outerwear",
        "top",
        "pants",
        "shorts",
        "underwear",
        "footwear",
        "socks",
        "headwear",
        "scarf",
        "gloves",
    }:
        return text
    return None


def infer_canonical_family(
    *,
    explicit_family: str | None,
    subcategory: str | None,
    statement: str = "",
    scope: dict[str, Any] | None = None,
) -> str | None:
    normalized_subcategory = normalize_family_label(subcategory)
    if normalized_subcategory:
        return normalized_subcategory

    scope = scope or {}
    scope_family = normalize_family_label(scope.get("product_family"))
    if scope_family:
        return scope_family

    scope_text_parts: list[str] = []
    for key in ("subcategory", "product_type", "product_feature", "fabric_feature"):
        value = scope.get(key)
        if isinstance(value, str) and value.strip():
            scope_text_parts.append(value)
    product_features = scope.get("product_features")
    if isinstance(product_features, list):
        scope_text_parts.extend(str(item) for item in product_features[:3])

    signature = infer_signature_from_text(
        text=" ".join(part for part in [statement, *scope_text_parts] if part),
        family_hint=None,
    )
    for family, _ in CANONICAL_FAMILY_PATTERNS:
        if family in signature.families:
            return family

    return normalize_family_label(explicit_family)


def normalize_scope_dict(
    *,
    category: str,
    subcategory: str | None,
    product_family: str | None,
    scope: dict[str, Any] | None,
) -> dict[str, Any]:
    normalized = dict(scope or {})
    normalized["category"] = category
    family = infer_canonical_family(
        explicit_family=product_family,
        subcategory=subcategory,
        statement=" ".join(
            str(part)
            for part in [
                normalized.get("product_type", ""),
                normalized.get("fabric_feature", ""),
            ]
            if part
        ),
        scope=normalized,
    )
    canonical_subcategory = family or normalize_family_label(subcategory) or _compact_text(subcategory) or None
    if canonical_subcategory:
        normalized["subcategory"] = canonical_subcategory
    if family:
        normalized["product_family"] = family
    return normalized


def apply_uv_bias_guard(
    *,
    statement: str,
    candidate_type: str,
    function_tags: list[str],
) -> tuple[str, list[str], bool]:
    if not _contains_uv_markers(statement):
        return statement, [], False
    if "uv_protection" in function_tags:
        return statement, [], False

    rewritten = _rewrite_uv_statement_as_conditional(statement, candidate_type=candidate_type)
    flags = ["uv_overreach_without_function_tag"]
    conditional_only = candidate_type not in {"risk_pattern", "claim_rule", "procedural_hint"}
    return rewritten, flags, conditional_only


def _rewrite_uv_statement_as_conditional(statement: str, *, candidate_type: str) -> str:
    text = _compact_text(statement)
    if not text:
        return statement
    conditional_prefix = "若商品对外宣称 UV/UPF/防晒 功能，"
    duplicate_prefix = conditional_prefix + conditional_prefix
    while duplicate_prefix in text:
        text = text.replace(duplicate_prefix, conditional_prefix)
    if candidate_type in {"risk_pattern", "claim_rule", "procedural_hint"}:
        if text.startswith(conditional_prefix) or text.startswith("若商品") or text.startswith("仅当商品"):
            return text
        if text.startswith("高风险："):
            body = text.removeprefix("高风险：")
            while body.startswith(conditional_prefix):
                body = body.removeprefix(conditional_prefix)
            return "高风险：" + conditional_prefix + body
        return conditional_prefix + text
    if text.startswith("仅当商品具备可验证的 UV/UPF 防护能力时，"):
        return text
    return f"仅当商品具备可验证的 UV/UPF 防护能力时，{text}"


def _contains_uv_markers(text: str) -> bool:
    normalized = (text or "").lower()
    return any(marker in normalized for marker in UV_MARKERS)


def _compact_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
