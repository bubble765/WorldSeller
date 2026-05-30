from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ProductFacetSignature:
    gender: str | None = None
    families: set[str] = field(default_factory=set)
    garment_markers: set[str] = field(default_factory=set)
    fit_markers: set[str] = field(default_factory=set)
    sleeve_markers: set[str] = field(default_factory=set)


GENDER_PATTERNS: dict[str, tuple[str, ...]] = {
    "male": ("男", "男士", "男款", "mens", "men", "male", "gentleman", "herren", "メンズ", "رجالي"),
    "female": ("女", "女士", "女款", "womens", "women", "female", "damen", "レディース", "نسائي"),
}

FAMILY_PATTERNS: dict[str, tuple[str, ...]] = {
    "outerwear": ("开衫", "外套", "夹克", "cardigan", "jacket", "hoodie", "parka", "coat", "windbreaker"),
    "top": ("短袖", "长袖", "t恤", "上衣", "背心", "shirt", "t-shirt", "tee", "top", "tank", "compression", "base layer"),
    "pants": ("长裤", "牛仔裤", "西裤", "休闲裤", "裤子", "jeans", "denim pants", "pants", "trousers", "slacks"),
    "shorts": ("短裤", "热裤", "shorts", "bike shorts", "running shorts"),
    "footwear": ("鞋", "皮鞋", "运动鞋", "靴", "凉鞋", "slipper", "shoe", "shoes", "sneaker", "sneakers", "boot", "boots", "sandal", "sandals"),
    "socks": ("袜", "短袜", "长袜", "sock", "socks"),
    "gloves": ("手套", "glove", "gloves", "mittens"),
    "headwear": ("帽", "cap", "hat", "visor", "bucket hat", "beanie"),
    "underwear": ("内裤", "内衣", "文胸", "bra", "brief", "briefs", "boxer", "boxers", "panties", "underwear"),
    "scarf": ("围巾", "scarf", "shawl", "muffler"),
}

GARMENT_MARKERS = {
    "cardigan": ("cardigan", "开衫"),
    "jacket": ("jacket", "夹克", "外套"),
    "shirt": ("shirt", "t-shirt", "tee", "衬衫", "t恤", "上衣"),
    "pants": ("pants", "trousers", "jeans", "denim pants", "牛仔裤", "长裤", "裤子"),
    "shorts": ("shorts", "短裤"),
    "dress": ("dress", "裙"),
    "skirt": ("skirt", "半身裙"),
    "hat": ("hat", "cap", "帽"),
    "shoe": ("shoe", "shoes", "sneaker", "sneakers", "boot", "boots", "sandal", "sandals", "鞋", "靴"),
    "sock": ("sock", "socks", "袜"),
    "glove": ("glove", "gloves", "手套"),
    "underwear": ("underwear", "brief", "briefs", "boxer", "boxers", "panties", "bra", "内裤", "内衣", "文胸"),
    "scarf": ("scarf", "shawl", "muffler", "围巾"),
}

FUNCTION_TAG_PATTERNS: dict[str, tuple[str, ...]] = {
    "uv_protection": (
        "uv", "upf", "spf", "防晒", "紫外线", "sun protection", "sun-protection", "sun protect", "uv cut",
    ),
    "cool_touch": ("凉感", "冷感", "接触冷感", "cool touch", "cool-touch", "cooling"),
    "quick_dry": ("速干", "快干", "quick dry", "quick-dry", "moisture wicking", "dry fit", "schnelltrocknend"),
    "packable": ("可收纳", "可折叠", "packable", "pocketable"),
    "wash_durability": ("耐洗", "可机洗", "wash durability", "washable", "machine washable"),
    "water_repellent": ("防泼水", "拒水", "water repellent", "water-resistant", "water resistant", "撥水"),
    "windproof": ("防风", "windproof", "wind resistant", "wind-resistant", "windbreaker", "softshell", "冲锋衣"),
    "waterproof": ("防水", "waterproof", "water proof", "hard shell", "hardshell", "雨衣", "冲锋衣"),
    "breathable": ("透气", "breathable", "透湿", "breathability", "ventilation", "mesh vent", "通风"),
    "abrasion_resistant": ("耐磨", "防刮", "抗刮", "抗撕裂", "ripstop", "abrasion", "durable shell"),
    "stretch": ("弹力", "弹性", "stretch", "4-way stretch", "四向弹"),
    "size_sensitive": ("尺码", "版型", "fit", "sizing", "plus size", "大码"),
    "heat_shield": ("隔热", "heat shield", "heat protection", "防热", "遮热"),
}

FUNCTION_TAG_CANDIDATE_PATTERNS: dict[str, dict[str, object]] = {
    "thermal_retention": {
        "markers": ("保暖", "御寒", "加绒", "抓绒", "fleece", "insulated", "thermal", "lined"),
        "reason": "保暖/加绒能力会影响外套、秋冬服饰的定位、检索和记忆复用",
    },
    "lightweight": {
        "markers": ("轻量", "轻薄", "lightweight", "ultralight", "featherlight"),
        "reason": "轻量性是外套、旅行服饰的稳定决策因素，但当前没有独立 function tag",
    },
    "multi_pocket": {
        "markers": ("多口袋", "大容量口袋", "口袋设计", "multi pocket", "multiple pockets", "cargo pocket"),
        "reason": "口袋能力在外套、工装和户外场景中经常影响购买与记忆检索",
    },
    "stain_resistant": {
        "markers": ("防污", "耐脏", "抗污", "stain resistant", "stain-resistant", "easy clean"),
        "reason": "防污/易清洁会影响通勤、童装、户外类商品的稳定偏好判断",
    },
    "odor_control": {
        "markers": ("抗菌", "抑菌", "除味", "防臭", "odor control", "anti odor", "anti-odor", "antibacterial"),
        "reason": "抗菌防异味常涉及功能宣称与合规，需要稳定 taxonomy 支撑",
    },
}

FIT_MARKERS = {
    "compression": ("compression", "tight fit", "紧身", "贴身"),
    "loose": ("loose", "oversized", "宽松"),
}

SLEEVE_MARKERS = {
    "short_sleeve": ("short sleeve", "短袖"),
    "long_sleeve": ("long sleeve", "长袖"),
    "sleeveless": ("sleeveless", "无袖", "背心"),
}


def infer_signature_from_text(
    *,
    text: str,
    family_hint: str | None = None,
) -> ProductFacetSignature:
    normalized = (text or "").lower()
    signature = ProductFacetSignature()

    for gender, markers in GENDER_PATTERNS.items():
        if any(marker in normalized for marker in markers):
            signature.gender = gender
            break

    for family, markers in FAMILY_PATTERNS.items():
        if any(marker in normalized for marker in markers):
            signature.families.add(family)

    if family_hint:
        signature.families.add(family_hint)

    for marker_name, markers in GARMENT_MARKERS.items():
        if any(marker in normalized for marker in markers):
            signature.garment_markers.add(marker_name)

    for marker_name, markers in FIT_MARKERS.items():
        if any(marker in normalized for marker in markers):
            signature.fit_markers.add(marker_name)

    for marker_name, markers in SLEEVE_MARKERS.items():
        if any(marker in normalized for marker in markers):
            signature.sleeve_markers.add(marker_name)

    return signature


def signatures_conflict(product_sig: ProductFacetSignature, candidate_sig: ProductFacetSignature) -> bool:
    if product_sig.gender and candidate_sig.gender and product_sig.gender != candidate_sig.gender:
        return True

    if product_sig.families and candidate_sig.families and product_sig.families.isdisjoint(candidate_sig.families):
        return True

    if product_sig.garment_markers and candidate_sig.garment_markers:
        if product_sig.garment_markers.isdisjoint(candidate_sig.garment_markers):
            outerwear_vs_top = (
                {"cardigan", "jacket"} & product_sig.garment_markers and {"shirt"} & candidate_sig.garment_markers
            ) or (
                {"cardigan", "jacket"} & candidate_sig.garment_markers and {"shirt"} & product_sig.garment_markers
            )
            if outerwear_vs_top:
                return True
            bottom_vs_top = (
                {"pants", "shorts", "dress", "skirt"} & product_sig.garment_markers and {"shirt"} & candidate_sig.garment_markers
            ) or (
                {"pants", "shorts", "dress", "skirt"} & candidate_sig.garment_markers and {"shirt"} & product_sig.garment_markers
            )
            if bottom_vs_top:
                return True

    if product_sig.sleeve_markers and candidate_sig.sleeve_markers and product_sig.sleeve_markers.isdisjoint(candidate_sig.sleeve_markers):
        if {"short_sleeve"} & product_sig.sleeve_markers and {"long_sleeve"} & candidate_sig.sleeve_markers:
            return True
        if {"long_sleeve"} & product_sig.sleeve_markers and {"short_sleeve"} & candidate_sig.sleeve_markers:
            return True

    return False


def build_product_signature(
    *,
    title: str,
    description: str = "",
    image_description: str = "",
    family_hint: str | None = None,
) -> ProductFacetSignature:
    return infer_signature_from_text(
        text=" ".join(part for part in [title, description, image_description] if part),
        family_hint=family_hint,
    )


def canonicalize_product_family(value: str | None) -> str | None:
    if not value:
        return value
    return PREFERRED_FAMILY_ALIAS_MAP.get(value, value)


def infer_function_tags_from_text(text: str) -> set[str]:
    normalized = (text or "").lower()
    inferred: set[str] = set()
    for tag, markers in FUNCTION_TAG_PATTERNS.items():
        if any(marker.lower() in normalized for marker in markers):
            inferred.add(tag)
    return inferred


def discover_function_tag_candidates(*, field_texts: dict[str, list[str]], existing_tags: list[str]) -> list[dict[str, str]]:
    existing_tag_set = {str(item) for item in existing_tags if str(item)}
    candidates: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for source_field, values in field_texts.items():
        for raw_value in values:
            phrase = " ".join(str(raw_value or "").split())
            if not phrase:
                continue

            matched_existing = infer_function_tags_from_text(phrase)
            if matched_existing:
                for tag in sorted(matched_existing):
                    if tag in existing_tag_set:
                        continue
                    dedupe_key = (source_field, tag)
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    candidates.append(
                        {
                            "phrase": phrase,
                            "normalized_candidate": tag,
                            "source_field": source_field,
                            "action": "map_existing",
                            "mapped_tag": tag,
                            "reason": "该短语已可映射到现有 function tag，但本次主标签未采用，可供人工复核",
                        }
                    )

            lowered = phrase.lower()
            for candidate_name, meta in FUNCTION_TAG_CANDIDATE_PATTERNS.items():
                if candidate_name in existing_tag_set:
                    continue
                markers = tuple(str(item).lower() for item in meta.get("markers", ()))
                if not any(marker in lowered for marker in markers):
                    continue
                dedupe_key = (source_field, candidate_name)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                candidates.append(
                    {
                        "phrase": phrase,
                        "normalized_candidate": candidate_name,
                        "source_field": source_field,
                        "action": "suggest_new_tag",
                        "mapped_tag": "",
                        "reason": str(meta.get("reason", "")),
                    }
                )

    return candidates[:8]


def normalize_text_seed(value: str, limit: int = 6) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff\s]+", " ", value or "")
    tokens = [token for token in cleaned.split() if token]
    return " ".join(tokens[:limit])
PREFERRED_FAMILY_ALIAS_MAP: dict[str, str] = {
    "arm_sleeve": "gloves",
    "accessory_textile": "scarf",
}
