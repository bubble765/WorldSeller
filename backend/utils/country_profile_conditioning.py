from __future__ import annotations

from typing import Any

from backend.schemas.country import CountryProfile
from backend.schemas.product import ProductProfile
from backend.utils.product_facets import infer_function_tags_from_text


UV_MARKERS = (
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
    "anti-uv",
    "anti uv",
    "sonnenschutz",
    "uv-schutz",
    "uvカット",
    "日焼け止め",
    "sun shirt",
    "sun hoodie",
    "rash guard",
    "beach cover up",
    "protection solaire",
    "anti-uv",
)

MEDICAL_UV_MARKERS = (
    "dermatologist",
    "skin cancer foundation",
    "皮肤科",
    "皮膚科",
    "anti-aging",
    "anti aging",
    "skincare",
    "美白",
    "白肌",
)


APPAREL_BASELINES: dict[str, dict[str, list[str]]] = {
    "US": {
        "consumer_preferences": [
            "Lightweight comfort and breathable wearability matter more than technical jargon for everyday apparel",
            "Accurate size guidance and real-life styling cues reduce hesitation and returns",
            "Versatile use across commute, casual outings, and travel improves conversion for everyday outerwear and apparel",
        ],
        "content_style": [
            "Lead with silhouette, comfort, and outfit versatility before any technical detail",
            "Use clear everyday language and concrete scenes instead of specialist category framing",
            "Show styling practicality: layering, pockets, drape, and ease of care",
        ],
        "platform_notes": [
            "Amazon.com: size chart clarity, material specificity, and image consistency strongly affect apparel conversion",
            "Amazon.com: pure white main image and clear variant structure remain basic apparel requirements",
        ],
        "local_keywords": [
            "lightweight outerwear",
            "lightweight jacket",
            "breathable jacket",
            "commute jacket",
            "travel outerwear",
            "everyday windbreaker",
        ],
    },
    "Japan": {
        "consumer_preferences": [
            "通勤・日常移动・突发天气应对等生活场景适配度，是轻量外套的重要判断因素",
            "薄手・轻量・易搭配是日常外套与夏季轻机能服饰的基础评价轴",
            "自然で上品な日本語表現とサイズ表の丁寧さが購買判断に直結する",
        ],
        "content_style": [
            "機能の誇張よりも、通勤・羽織り・着回しの具体的な生活導线を先に伝える",
            "素材感、版型、体型カバー、軽さなど服飾の基本価値を明確にする",
            "短く自然な日本語で、機械翻訳感のない表現を保つ",
        ],
        "platform_notes": [
            "Amazon Japan：白背景主图、自然な日语、厘米尺寸表是服饰类基础要求",
            "楽天：尺码、材质、穿搭场景描述的完整度会显著影响转化",
        ],
        "local_keywords": [
            "軽量 ジャケット",
            "薄手 アウター",
            "通勤 ジャケット",
            "オフィス カジュアル 羽織り",
            "撥水 ジャケット",
            "日常使い アウター",
        ],
    },
    "France": {
        "consumer_preferences": [
            "Style and silhouette often come before technical framing in everyday apparel",
            "Lightweight comfort, elegant drape, and day-to-evening versatility are strong signals",
            "French shoppers respond to refined styling more than overt performance positioning",
        ],
        "content_style": [
            "Lead with style, silhouette, and ease of wear for daily life",
            "Keep copy fashion-oriented and avoid over-technical framing for ordinary apparel",
            "Material feel, fit, and styling context should be more prominent than claims language",
        ],
        "platform_notes": [
            "Amazon.fr: French fiber composition, sizing clarity, and polished imagery are core apparel basics",
            "Fashion-led presentation generally performs better than overtly technical outerwear framing",
        ],
        "local_keywords": [
            "veste légère",
            "veste respirante",
            "veste de mi-saison",
            "surchemise légère",
            "veste urbaine",
            "veste quotidienne",
        ],
    },
    "Germany": {
        "consumer_preferences": [
            "German apparel buyers value material specificity, fit clarity, and durability proof",
            "Function matters, but ordinary apparel should still start from fabric, fit, and care transparency",
            "Reliable sizing and full composition labeling are stronger baseline signals than broad lifestyle copy",
        ],
        "content_style": [
            "Lead with material composition, comfort, and practical use before technical extrapolation",
            "Use precise, evidence-friendly wording and avoid speculative function claims",
            "Fit, care, and durability information should be explicit in apparel messaging",
        ],
        "platform_notes": [
            "Amazon.de: German-language composition, sizing, and care details are essential apparel requirements",
            "German buyers scrutinize returns, reviews, and product specifics more than aspirational copy",
        ],
        "local_keywords": [
            "leichte Jacke",
            "atmungsaktive Jacke",
            "Übergangsjacke",
            "Alltagsjacke",
            "winddichte Jacke",
            "leichte Outdoorjacke",
        ],
    },
    "GCC": {
        "consumer_preferences": [
            "Breathability, comfort in heat, and practical coverage are core baseline signals for everyday apparel",
            "Coverage, drape, and non-transparent fabric matter more than technical jargon in many apparel categories",
            "Arabic-friendly presentation and generous size availability improve trust and conversion",
        ],
        "content_style": [
            "Lead with breathable comfort, modest styling, and suitability for everyday heat",
            "Highlight coverage, drape, and outfit practicality before any technical category narrative",
            "Use clear family-use and dailywear framing rather than niche specialist language",
        ],
        "platform_notes": [
            "Noon / Amazon.ae: Arabic-friendly copy, modest imagery, and size clarity are basic apparel expectations",
            "Visual modesty and opacity cues are important whenever the product relies on coverage-oriented presentation",
        ],
        "local_keywords": [
            "جاكيت خفيف",
            "جاكيت يومي",
            "ملابس خفيفة محتشمة",
            "جاكيت مقاوم للرياح",
            "ملابس يومية عملية",
            "جاكيت سفر خفيف",
        ],
    },
}


def condition_country_profile(profile: CountryProfile, product_profile: ProductProfile) -> CountryProfile:
    if _allow_uv_context(product_profile):
        return profile

    payload = profile.model_dump()
    current_tags = {str(item) for item in getattr(product_profile, "function_tags", []) or []}
    for key in [
        "consumer_preferences",
        "content_style",
        "commerce_concerns",
        "platform_notes",
        "holiday_and_seasonality",
        "local_keywords",
        "evidence_sources",
    ]:
        payload[key] = _filter_text_list(payload.get(key, []), current_tags=current_tags)

    filtered_rules: list[dict[str, Any]] = []
    for rule in payload.get("risk_rules", []):
        if not isinstance(rule, dict):
            continue
        text = " ".join(str(rule.get(field, "")) for field in ["risk_type", "description", "action"])
        if _should_filter_text(text, current_tags=current_tags):
            continue
        filtered_rules.append(rule)
    payload["risk_rules"] = filtered_rules

    baseline = APPAREL_BASELINES.get(profile.market, {})
    for key, fallback_items in baseline.items():
        existing = list(payload.get(key, []) or [])
        payload[key] = _merge_unique(existing, fallback_items)

    return CountryProfile(**payload)


def build_function_scope_guardrails(product_profile: ProductProfile) -> str:
    function_tags = list(getattr(product_profile, "function_tags", []) or [])
    tag_text = ", ".join(function_tags) if function_tags else "无明确功能标签"
    lines = [f"- 当前商品 function_tags：{tag_text}。"]
    if not _allow_uv_context(product_profile):
        lines.extend(
            [
                "- 当前商品没有明确的 UV/UPF/防晒 证据，不得将其定位为防晒服、UPF 商品或 UV protection 商品。",
                "- 禁止生成或暗示以下卖点：UPF 数值、UV block 百分比、sun protection、anti-UV、UVカット、dermatologist recommended、Skin Cancer Foundation。",
                "- 若需要讨论相关风险，只能以条件句表达，例如“若未来补充 UV 认证后，可再评估相关功能宣称”。",
            ]
        )
    return "\n".join(lines)


def _allow_uv_context(product_profile: ProductProfile) -> bool:
    function_tags = {str(item) for item in getattr(product_profile, "function_tags", []) or []}
    if "uv_protection" in function_tags:
        return True
    evidence_parts = [
        getattr(product_profile, "title", ""),
        *list(getattr(product_profile, "certifications", []) or []),
        *list(getattr(product_profile, "non_editable_facts", []) or []),
        *list(getattr(product_profile, "core_functions", []) or []),
        *list(getattr(product_profile, "selling_points_raw", []) or []),
    ]
    evidence_text = " ".join(str(item) for item in evidence_parts if item)
    inferred = infer_function_tags_from_text(evidence_text)
    return "uv_protection" in inferred


def _filter_text_list(items: list[Any], *, current_tags: set[str]) -> list[str]:
    filtered: list[str] = []
    for item in items or []:
        text = str(item).strip()
        if not text or _should_filter_text(text, current_tags=current_tags):
            continue
        filtered.append(text)
    return filtered


def _contains_uv_bias(text: str) -> bool:
    normalized = str(text or "").lower()
    return any(marker in normalized for marker in [*UV_MARKERS, *MEDICAL_UV_MARKERS])


def _should_filter_text(text: str, *, current_tags: set[str]) -> bool:
    if _contains_uv_bias(text):
        return True
    inferred_tags = infer_function_tags_from_text(text)
    if inferred_tags and current_tags and inferred_tags.isdisjoint(current_tags):
        return True
    if inferred_tags and not current_tags:
        return True
    return False


def _merge_unique(existing: list[str], fallback: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in [*existing, *fallback]:
        value = str(item).strip()
        if not value:
            continue
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(value)
    return merged
