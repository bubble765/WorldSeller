"""
ProductAgent: parses raw ProductInput into a structured ProductProfile.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from backend.config import settings
from backend.schemas.product import (
    ApparelFunctionTag,
    PreferredApparelProductFamily,
    ApparelUseCaseTag,
    ProductInput,
    ProductProfile,
)
from backend.utils.product_facets import (
    build_product_signature,
    canonicalize_product_family,
    discover_function_tag_candidates,
    infer_function_tags_from_text,
)
from backend.utils.llm_client import get_instructor_client, get_raw_openai_client, call_with_retry

logger = logging.getLogger(__name__)

CLAIM_TAG_EVIDENCE_RULES: dict[str, tuple[str, ...]] = {
    "uv_protection": (
        "uv", "upf", "spf", "防晒", "紫外线", "sun protection", "sun-protection", "sunprotect", "uv cut", "uv-cut",
    ),
    "cool_touch": ("凉感", "冷感", "接触冷感", "cool touch", "cool-touch", "cooling"),
    "quick_dry": ("速干", "快干", "quick dry", "quick-dry", "moisture wicking", "dry fit", "schnelltrocknend"),
    "water_repellent": ("防泼水", "拒水", "water repellent", "water-resistant", "water resistant", "撥水"),
    "windproof": ("防风", "windproof", "wind resistant", "wind-resistant", "windbreaker", "softshell", "冲锋衣"),
    "waterproof": ("防水", "waterproof", "water proof", "hard shell", "hardshell", "雨衣", "冲锋衣"),
    "breathable": ("透气", "breathable", "透湿", "breathability", "ventilation", "mesh vent", "通风"),
    "abrasion_resistant": ("耐磨", "防刮", "抗刮", "抗撕裂", "ripstop", "abrasion", "durable shell"),
    "packable": ("可收纳", "可折叠", "packable", "pocketable"),
    "wash_durability": ("耐洗", "可机洗", "wash durability", "washable", "machine washable"),
    "heat_shield": ("隔热", "heat shield", "heat protection", "防热", "遮热"),
}

UV_SIGNAL_PATTERNS = [
    "uv",
    "upf",
    "spf",
    "防晒",
    "紫外线",
    "sun protection",
    "sun-protection",
    "sunprotect",
    "uv cut",
    "uv-cut",
]

FAMILY_HINTS: list[tuple[str, str]] = [
    ("footwear", r"(鞋|皮鞋|运动鞋|靴|凉鞋|slipper|shoe|shoes|sneaker|sneakers|boot|boots|sandal|sandals)"),
    ("socks", r"(袜|短袜|长袜|sock|socks)"),
    ("gloves", r"(手套|glove|gloves|mittens)"),
    ("headwear", r"(帽|cap|hat|visor|bucket hat|sun hat)"),
    ("underwear", r"(内裤|内衣|文胸|bra|brief|briefs|boxer|boxers|panties|underwear)"),
    ("scarf", r"(围巾|scarf|shawl|muffler)"),
    ("pants", r"(牛仔裤|长裤|西裤|休闲裤|裤子|jeans|denim pants|pants|trousers|slacks)"),
    ("shorts", r"(短裤|热裤|shorts|bike shorts|running shorts)"),
    ("outerwear", r"(开衫|外套|夹克|风衣|防晒衣|cardigan|jacket|hoodie|parka|coat|windbreaker)"),
    ("top", r"(短袖|长袖|背心|t恤|上衣|打底|紧身|短袖衫|long sleeve|short sleeve|t-shirt|tee|shirt|top|tank|compression|base layer)"),
]


def _build_stable_product_id(product_input: ProductInput) -> str:
    payload = {
        "title": product_input.title.strip(),
        "description": product_input.description.strip(),
        "materials": sorted(item.strip() for item in product_input.materials),
        "certifications": sorted(item.strip() for item in product_input.certifications),
        "platform": product_input.platform.strip(),
        "target_markets": sorted(item.strip() for item in product_input.target_markets),
        "image_description": product_input.image_description.strip(),
        "image_fingerprints": sorted(product_input.image_fingerprints),
        "price_usd": product_input.price_usd,
        "category": product_input.category,
        "subcategory": product_input.subcategory.strip(),
        "product_family": product_input.product_family,
        "product_family_secondary": sorted(product_input.product_family_secondary),
        "function_tags": sorted(product_input.function_tags),
        "use_case_tags": sorted(product_input.use_case_tags),
    }
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return f"prod_{digest}"


def _guess_media_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "image/jpeg"


def _build_product_prompt(product_input: ProductInput) -> str:
    image_hint = "已附商品图片，请结合图片判断版型、视觉风格、覆盖范围、穿着场景和可见细节。" if (product_input.image_paths or product_input.image_urls) else "未附图片，仅根据文本与图片描述分析。"
    return f"""You are a product analyst for an e-commerce localization platform.
Extract structured information from this product listing for multi-market analysis.
The current system scope is apparel only.

Product Title: {product_input.title}
Description: {product_input.description}
Materials: {product_input.materials}
Certifications: {', '.join(product_input.certifications) if product_input.certifications else 'None listed'}
Platform: {product_input.platform}
Target Markets: {', '.join(product_input.target_markets)}
Image Description: {product_input.image_description or 'Not provided'}
Pre-labeled category: {product_input.category or 'None'}
Pre-labeled subcategory: {product_input.subcategory or 'None'}
Pre-labeled product_family: {product_input.product_family or 'None'}
Pre-labeled product_family_secondary: {product_input.product_family_secondary or 'None'}
Pre-labeled function_tags: {product_input.function_tags or 'None'}
Pre-labeled use_case_tags: {product_input.use_case_tags or 'None'}
Image Handling: {image_hint}

Extract:
1. category: must be apparel
2. subcategory_hint: legacy coarse label, keep it short and aligned with the family
3. product_family_primary: choose exactly one from [outerwear, top, pants, shorts, underwear, footwear, socks, headwear, scarf, gloves]
4. product_family_secondary: optional secondary choices from the same fixed set
5. product_family_confidence: 0.0-1.0
6. function_tags: choose 0-4 from [uv_protection, cool_touch, quick_dry, packable, wash_durability, water_repellent, windproof, waterproof, breathable, abrasion_resistant, stretch, size_sensitive, heat_shield]
7. use_case_tags: choose 2-4 from [commute, office_casual, sports, travel, driving, outdoor_walk, cycling, outdoor_work, dailywear]
8. core_functions: What the product physically does. Only include capabilities that are clearly supported by the title, description, or image.
9. visual_features: How it looks (color, silhouette, styling cues, visible construction)
10. selling_points_raw: Key value propositions before market adaptation
11. modifiable_assets: What can be changed per market (imagery angle, copy tone, model selection)
12. non_editable_facts: Fixed facts that cannot be changed (UPF rating, materials, certifications)
13. risk_sensitive_declarations: Claims that might violate platform rules or cultural norms
14. primary_use_case: One short phrase describing the main use context

Rules:
- Do not invent new taxonomy labels outside the fixed lists.
- If the pre-labeled fields are present and reasonable, keep them.
- Prefer broader families over narrow product-specific labels.
- Use secondary family only when the item genuinely sits between two families.
- If images are attached, use them to refine visual_features, use_case_tags, product_family, and coverage-related functions.
- Do not infer uv_protection unless the title, description, certifications, image content, or image description provides explicit evidence for UV/UPF/sun-protection claims.
- For shell jackets / 冲锋衣 / windbreaker-like products, use function_tags such as windproof / waterproof / breathable / abrasion_resistant only when the text or image cues explicitly support them.
- Compression tops, T-shirts, short sleeves, base layers, and undershirts belong to product_family_primary=top, not outerwear.
- Short sleeves / 短袖 should stay in product_family_primary=top. Treat sleeve length as a style cue, not a separate primary family.
- Jeans, denim trousers, long pants, suit pants, and casual pants belong to product_family_primary=pants, not shorts.
- Only use product_family_primary=shorts when the garment hem is clearly above the knee / mid-thigh or the title/description explicitly says shorts.
- Skirts, dresses, and one-piece garments are edge cases. In this system, still map them to the closest stable commercial family instead of creating new primary labels.
- Shorts and bike shorts belong to product_family_primary=shorts.
- Shoes, sneakers, boots, sandals and similar items belong to product_family_primary=footwear.
- Socks belong to product_family_primary=socks; gloves belong to product_family_primary=gloves; scarves belong to product_family_primary=scarf; bras/briefs/boxers/panties belong to product_family_primary=underwear.
- Legacy labels such as arm_sleeve / accessory_textile should be avoided in new outputs.
- Return JSON only. Do not wrap the JSON in markdown fences.

Be specific and concrete, not generic."""


def _build_multimodal_messages(product_input: ProductInput, *, provider: str) -> list[dict]:
    prompt = _build_product_prompt(product_input)
    image_urls = [item for item in product_input.image_urls if item][:3]
    if provider == "tencent":
        return _build_tencent_multimodal_messages(product_input, prompt=prompt)

    if not product_input.image_paths:
        return [{"role": "user", "content": prompt}]

    content: list[dict] = [{"type": "text", "text": prompt}]
    for raw_path in product_input.image_paths[:3]:
        path = Path(raw_path)
        if not path.exists():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("utf-8")
        media_type = _guess_media_type(path)
        if provider == "anthropic":
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": encoded,
                    },
                }
            )
        else:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{media_type};base64,{encoded}",
                    },
                }
            )
    return [{"role": "user", "content": content}]


def _extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if not stripped:
        raise ValueError("empty model response")
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start >= 0 and end > start:
        candidate = stripped[start:end + 1]
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("response does not contain a JSON object")


def _build_tencent_text_only_messages(product_input: ProductInput) -> list[dict]:
    return [{"role": "user", "content": [{"type": "text", "text": _build_product_prompt(product_input)}]}]


def _build_tencent_multimodal_messages(
    product_input: ProductInput,
    *,
    prompt: str,
    source: str = "inline_data_url",
) -> list[dict]:
    content: list[dict] = [{"type": "text", "text": prompt}]
    if source == "remote_url":
        for image_url in [item for item in product_input.image_urls if item][:3]:
            content.append({"type": "image_url", "image_url": {"url": image_url}})
        return [{"role": "user", "content": content}]

    for raw_path in product_input.image_paths[:3]:
        path = Path(raw_path)
        if not path.exists():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("utf-8")
        media_type = _guess_media_type(path)
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{media_type};base64,{encoded}",
                },
            }
        )
    return [{"role": "user", "content": content}]


def _split_loose_list(value) -> list[str]:
    invalid_markers = {"", "none", "null", "n/a", "na", "无", "暂无"}
    if value is None:
        return []
    if isinstance(value, list):
        cleaned: list[str] = []
        for item in value:
            normalized = str(item).strip()
            if normalized.lower() in invalid_markers or normalized in invalid_markers:
                continue
            cleaned.append(normalized)
        return cleaned
    if isinstance(value, str):
        normalized = value.replace("；", ",").replace("，", ",").replace("\n", ",")
        cleaned = []
        for item in normalized.split(","):
            candidate = item.strip(" -")
            if candidate.lower() in invalid_markers or candidate in invalid_markers:
                continue
            if candidate:
                cleaned.append(candidate)
        return cleaned
    candidate = str(value).strip()
    if candidate.lower() in invalid_markers or candidate in invalid_markers:
        return []
    return [candidate]


def _normalize_product_payload(payload: dict) -> dict:
    normalized = dict(payload)
    list_fields = [
        "product_family_secondary",
        "core_functions",
        "visual_features",
        "selling_points_raw",
        "modifiable_assets",
        "non_editable_facts",
        "risk_sensitive_declarations",
    ]
    for field in list_fields:
        normalized[field] = _split_loose_list(normalized.get(field))

    normalized["function_tags"] = [
        item for item in _split_loose_list(normalized.get("function_tags"))
        if item in ApparelFunctionTag.__args__
    ]
    normalized["use_case_tags"] = [
        item for item in _split_loose_list(normalized.get("use_case_tags"))
        if item in ApparelUseCaseTag.__args__
    ]
    return normalized


def _format_validation_errors(exc: ValidationError) -> str:
    lines = []
    for err in exc.errors():
        field = " -> ".join(str(loc) for loc in err["loc"])
        lines.append(f"{field}: {err['msg']}")
    return "\n".join(lines)


def _has_explicit_uv_signal(product_input: ProductInput) -> bool:
    haystack = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
            *product_input.certifications,
        ]
    ).lower()
    return any(pattern in haystack for pattern in UV_SIGNAL_PATTERNS)


def _has_explicit_claim_signal(product_input: ProductInput, tag: str) -> bool:
    patterns = CLAIM_TAG_EVIDENCE_RULES.get(tag)
    if not patterns:
        return True
    haystack = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
            *product_input.certifications,
            *product_input.materials,
        ]
    ).lower()
    return any(pattern in haystack for pattern in patterns)


def _infer_product_family_from_text(product_input: ProductInput) -> str | None:
    haystack = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
            product_input.subcategory,
        ]
    ).lower()
    for family, pattern in FAMILY_HINTS:
        if re.search(pattern, haystack, flags=re.IGNORECASE):
            return family
    return None


def _sanitize_profile_taxonomy(
    *,
    product_input: ProductInput,
    product_family: str,
    secondary_families: list[str],
    function_tags: list[str],
    risk_sensitive_declarations: dict[str, str],
) -> tuple[str, list[str], list[str], dict[str, str]]:
    inferred_family = _infer_product_family_from_text(product_input)
    if product_input.product_family is None and inferred_family and inferred_family != product_family:
        logger.info("Override product_family from %s to %s based on lexical cues", product_family, inferred_family)
        product_family = inferred_family

    product_family = canonicalize_product_family(product_family) or product_family

    title_and_desc = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
        ]
    ).lower()
    if product_input.product_family is None:
        has_jeans_or_pants_cue = any(
            marker in title_and_desc
            for marker in ["牛仔裤", "长裤", "裤子", "jeans", "denim pants", "trousers", "slacks"]
        )
        has_explicit_shorts_cue = any(
            marker in title_and_desc
            for marker in ["短裤", "shorts", "bermuda", "jorts"]
        )
        if has_jeans_or_pants_cue and not has_explicit_shorts_cue and product_family == "shorts":
            logger.info("Override product_family from shorts to pants based on explicit jeans/pants lexical cues")
            product_family = "pants"

    secondary_families = [
        canonicalize_product_family(item) or item
        for item in secondary_families
        if item
    ]
    secondary_families = [item for item in secondary_families if item and item != product_family][:2]

    explicit_input_tag_set = set(product_input.function_tags or [])
    removed_tags: set[str] = set()
    cleaned_tags: list[str] = []
    for tag in function_tags:
        if tag in explicit_input_tag_set or _has_explicit_claim_signal(product_input, tag):
            cleaned_tags.append(tag)
        else:
            removed_tags.add(tag)
    function_tags = cleaned_tags

    if removed_tags:
        logger.info("Removing inferred function tags without explicit evidence: %s", sorted(removed_tags))
        risk_sensitive_declarations = {
            key: value
            for key, value in risk_sensitive_declarations.items()
            if not any(marker in key.lower() for marker in ["uv", "spf", "sun", "cool", "dry", "water", "wash", "heat"])
        }

    signature = build_product_signature(
        title=product_input.title,
        description=product_input.description,
        image_description=product_input.image_description,
        family_hint=product_family,
    )
    if signature.families and product_family not in signature.families:
        preferred_family = next(iter(signature.families))
        logger.info("Align product_family to signature-derived family: %s -> %s", product_family, preferred_family)
        product_family = preferred_family
        secondary_families = [item for item in secondary_families if item != product_family]

    return product_family, secondary_families, function_tags, risk_sensitive_declarations


def _apply_function_tag_fallback(
    *,
    product_input: ProductInput,
    function_tags: list[str],
    core_functions: list[str],
    visual_features: list[str],
    selling_points_raw: list[str],
) -> list[str]:
    if product_input.function_tags:
        return list(dict.fromkeys(product_input.function_tags))[:4]

    evidence_text = " ".join(
        [
            product_input.title,
            product_input.description,
            product_input.image_description,
            *product_input.materials,
            *product_input.certifications,
            *core_functions[:5],
            *visual_features[:5],
            *selling_points_raw[:6],
        ]
    )
    inferred = infer_function_tags_from_text(evidence_text)
    merged = list(dict.fromkeys([*function_tags, *sorted(inferred)]))
    return merged[:4]


async def _repair_tencent_payload(raw_client, cfg: dict, product_input: ProductInput, payload: dict, validation_errors: str) -> dict:
    repair_prompt = (
        f"{_build_product_prompt(product_input)}\n\n"
        f"The previous JSON did not match the schema.\n"
        f"Validation errors:\n{validation_errors}\n\n"
        f"Previous JSON:\n{json.dumps(payload, ensure_ascii=False)}\n\n"
        "Return corrected JSON only. Every list field must be a JSON array. "
        "function_tags and use_case_tags must use only the allowed enum values from the prompt."
    )
    repair_response = await raw_client.chat.completions.create(
        model=cfg["model"],
        temperature=0,
        max_tokens=cfg.get("max_tokens", 1000),
        messages=[{"role": "user", "content": [{"type": "text", "text": repair_prompt}]}],
    )
    repair_choice = repair_response.choices[0] if getattr(repair_response, "choices", None) else None
    repair_message = getattr(repair_choice, "message", None)
    repair_content = getattr(repair_message, "content", "") if repair_message else ""
    return _extract_json_object(repair_content if isinstance(repair_content, str) else json.dumps(repair_content, ensure_ascii=False))


async def _run_tencent_youtu_vita(product_input: ProductInput) -> ProductProfileOutput:
    raw_client, cfg = get_raw_openai_client("product_intake")
    cfg.pop("_provider", None)
    has_image_paths = any(Path(raw_path).exists() for raw_path in product_input.image_paths[:3])
    has_image_urls = bool([item for item in product_input.image_urls if item][:3])

    response = None
    multimodal_errors: list[str] = []
    if has_image_paths:
        try:
            logger.info("Tencent product intake: trying inline image data URLs")
            response = await raw_client.chat.completions.create(
                messages=_build_tencent_multimodal_messages(
                    product_input,
                    prompt=_build_product_prompt(product_input),
                    source="inline_data_url",
                ),
                **cfg,
            )
        except Exception as exc:
            multimodal_errors.append(f"inline_data_url={exc}")
            logger.warning("Tencent multimodal intake with inline image data failed: %s", exc)

    if response is None and has_image_urls:
        try:
            logger.info("Tencent product intake: trying remote image URLs")
            response = await raw_client.chat.completions.create(
                messages=_build_tencent_multimodal_messages(
                    product_input,
                    prompt=_build_product_prompt(product_input),
                    source="remote_url",
                ),
                **cfg,
            )
        except Exception as exc:
            multimodal_errors.append(f"remote_url={exc}")
            logger.warning("Tencent multimodal intake with remote image URL failed: %s", exc)

    if response is None:
        if multimodal_errors:
            logger.warning(
                "Tencent multimodal product intake exhausted image strategies, fallback to text-only: %s",
                " | ".join(multimodal_errors),
            )
        response = await raw_client.chat.completions.create(
            messages=_build_tencent_text_only_messages(product_input),
            **cfg,
        )

    choice = response.choices[0] if getattr(response, "choices", None) else None
    message = getattr(choice, "message", None)
    content = getattr(message, "content", "") if message else ""
    payload = _extract_json_object(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
    payload = _normalize_product_payload(payload)
    try:
        return ProductProfileOutput.model_validate(payload)
    except ValidationError as exc:
        repaired_payload = await _repair_tencent_payload(
            raw_client,
            cfg,
            product_input,
            payload,
            _format_validation_errors(exc),
        )
        repaired_payload = _normalize_product_payload(repaired_payload)
        try:
            return ProductProfileOutput.model_validate(repaired_payload)
        except ValidationError as repair_exc:
            raise ValueError(f"youtu-vita response validation failed after repair: {repair_exc}") from repair_exc


class ProductProfileOutput(BaseModel):
    category: Literal["apparel"] = Field(description="Top category. Current system scope is apparel only.")
    subcategory_hint: str = Field(description="Legacy helper label. Keep coarse and reuse the product family wording.")
    product_family_primary: PreferredApparelProductFamily = Field(description="Primary apparel family")
    product_family_secondary: list[PreferredApparelProductFamily] = Field(default_factory=list, description="Optional secondary apparel families")
    product_family_confidence: float = Field(ge=0.0, le=1.0, description="Confidence for the primary family selection")
    function_tags: list[ApparelFunctionTag] = Field(default_factory=list, description="Choose only from the allowed function tag set")
    use_case_tags: list[ApparelUseCaseTag] = Field(default_factory=list, description="Choose only from the allowed use-case tag set")
    core_functions: list[str] = Field(description="Core functional benefits, 3-5 items")
    visual_features: list[str] = Field(description="Visual/aesthetic features, 3-5 items")
    selling_points_raw: list[str] = Field(description="Raw selling points before localization, 5-8 items")
    modifiable_assets: list[str] = Field(description="Assets that can be adapted per market, e.g. imagery, copy")
    non_editable_facts: list[str] = Field(description="Fixed facts: certifications, materials, dimensions")
    risk_sensitive_declarations: list[str] = Field(description="Claims that may trigger regulatory/cultural risk")
    primary_use_case: str = Field(description="Primary use case in one phrase")


async def run_product_agent(product_input: ProductInput) -> ProductProfile:
    """
    Parse ProductInput → ProductProfile via LLM structured extraction.
    """
    provider = settings.LLM_PROVIDER

    if provider == "tencent":
        output = await _run_tencent_youtu_vita(product_input)
    else:
        client, cfg = get_instructor_client("product_intake")
        cfg.pop("_provider", None)
        messages = _build_multimodal_messages(product_input, provider=provider)
        try:
            output = await call_with_retry(
                client,
                ProductProfileOutput,
                messages,
                **cfg,
            )
        except Exception as exc:
            if product_input.image_paths:
                logger.warning("Product multimodal intake failed, fallback to text-only: %s", exc)
                output = await call_with_retry(
                    client,
                    ProductProfileOutput,
                    [{"role": "user", "content": _build_product_prompt(product_input)}],
                    **cfg,
                )
            else:
                raise

    # Convert list → dict for modifiable_assets
    if isinstance(output.modifiable_assets, list):
        modifiable_assets = {item: True for item in output.modifiable_assets}
    else:
        modifiable_assets = output.modifiable_assets or {}

    # Convert list → dict for risk_sensitive_declarations
    if isinstance(output.risk_sensitive_declarations, list):
        risk_sensitive_declarations = {item: "review_required" for item in output.risk_sensitive_declarations}
    else:
        risk_sensitive_declarations = output.risk_sensitive_declarations or {}

    category = product_input.category or output.category
    product_family = product_input.product_family or output.product_family_primary
    secondary_families = product_input.product_family_secondary or output.product_family_secondary
    function_tags = product_input.function_tags or output.function_tags
    use_case_tags = product_input.use_case_tags or output.use_case_tags
    subcategory = product_input.subcategory.strip() or output.subcategory_hint.strip() or product_family
    confidence = output.product_family_confidence
    if product_input.product_family is not None:
        confidence = 1.0

    secondary_families = [
        item for item in secondary_families
        if item and item != product_family
    ][:2]
    function_tags = _apply_function_tag_fallback(
        product_input=product_input,
        function_tags=list(dict.fromkeys(function_tags)),
        core_functions=output.core_functions,
        visual_features=output.visual_features,
        selling_points_raw=output.selling_points_raw,
    )
    use_case_tags = list(dict.fromkeys(use_case_tags))[:4]
    product_family, secondary_families, function_tags, risk_sensitive_declarations = _sanitize_profile_taxonomy(
        product_input=product_input,
        product_family=product_family,
        secondary_families=secondary_families,
        function_tags=function_tags,
        risk_sensitive_declarations=risk_sensitive_declarations,
    )

    return ProductProfile(
        product_id=_build_stable_product_id(product_input),
        title=product_input.title,
        materials=product_input.materials,
        certifications=product_input.certifications or [],
        target_markets=product_input.target_markets,
        core_functions=output.core_functions,
        visual_features=output.visual_features,
        selling_points_raw=output.selling_points_raw,
        modifiable_assets=modifiable_assets,
        non_editable_facts=output.non_editable_facts,
        risk_sensitive_declarations=risk_sensitive_declarations,
        category=category,
        subcategory=subcategory,
        product_family=product_family,
        product_family_secondary=secondary_families,
        product_family_confidence=confidence,
        function_tags=function_tags,
        function_tag_candidates=discover_function_tag_candidates(
            field_texts={
                "core_functions": output.core_functions,
                "visual_features": output.visual_features,
                "selling_points_raw": output.selling_points_raw,
                "title": [product_input.title],
                "description": [product_input.description],
            },
            existing_tags=function_tags,
        ),
        use_case_tags=use_case_tags,
    )
