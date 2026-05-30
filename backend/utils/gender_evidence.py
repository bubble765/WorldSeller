from __future__ import annotations

from dataclasses import dataclass, field

from backend.utils.product_facets import infer_signature_from_text


@dataclass
class GenderEvidenceSummary:
    inferred_gender: str = "neutral"
    confidence: str = "weak"
    allow_gendered_positioning: bool = False
    rationale: str = ""
    evidence_lines: list[str] = field(default_factory=list)

    def as_markdown(self) -> str:
        lines = [
            "## Gender Evidence",
            f"- inferred_gender: {self.inferred_gender}",
            f"- confidence: {self.confidence}",
            f"- allow_gendered_positioning: {'yes' if self.allow_gendered_positioning else 'no'}",
        ]
        if self.rationale:
            lines.append(f"- rationale: {self.rationale}")
        for item in self.evidence_lines[:5]:
            lines.append(f"- evidence: {item}")
        return "\n".join(lines)


def summarize_gender_evidence(
    *,
    product_title: str,
    product_family: str,
    core_functions: list[str],
    visual_features: list[str],
    selling_points_raw: list[str],
    trend_matches: list[object],
    competitor_insights: dict,
    web_research,
) -> GenderEvidenceSummary:
    female_groups: set[str] = set()
    male_groups: set[str] = set()
    evidence_lines: list[str] = []

    direct_gender = _direct_product_gender(
        product_title=product_title,
        product_family=product_family,
        core_functions=core_functions,
        visual_features=visual_features,
        selling_points_raw=selling_points_raw,
    )
    if direct_gender:
        if direct_gender == "female":
            female_groups.add("product")
        elif direct_gender == "male":
            male_groups.add("product")
        evidence_lines.append(f"product:{direct_gender}")

    trend_gender = _collect_group_gender(
        [
            " ".join(
                [
                    getattr(item, "keyword", "") or "",
                    getattr(item, "keyword_local", "") or "",
                    getattr(item, "relevance_reason", "") or "",
                    getattr(item, "overall_reason", "") or "",
                ]
            )
            for item in trend_matches[:5]
        ]
    )
    if trend_gender:
        if trend_gender == "female":
            female_groups.add("trend")
        else:
            male_groups.add("trend")
        evidence_lines.append(f"trend:{trend_gender}")

    competitor_gender = _collect_group_gender(
        [
            *list(competitor_insights.get("purchase_motivations", []) or []),
            *list(competitor_insights.get("common_complaints", []) or []),
            *list(competitor_insights.get("decision_barriers", []) or []),
            *list(competitor_insights.get("differentiation_opportunities", []) or []),
        ]
    )
    if competitor_gender:
        if competitor_gender == "female":
            female_groups.add("competitor")
        else:
            male_groups.add("competitor")
        evidence_lines.append(f"competitor:{competitor_gender}")

    web_gender = _collect_group_gender(
        [
            *list(getattr(web_research, "top_keywords", []) or []),
            *list(getattr(web_research, "trend_summary_lines", []) or []),
            *list(getattr(web_research, "consumer_phrase_lines", []) or []),
            *[
                f"{getattr(item, 'title', '')} {getattr(item, 'snippet', '')}"
                for item in list(getattr(web_research, "trend_results", []) or [])[:4]
            ],
            *[
                f"{getattr(item, 'title', '')} {getattr(item, 'snippet', '')}"
                for item in list(getattr(web_research, "consumer_results", []) or [])[:4]
            ],
        ]
    )
    if web_gender:
        if web_gender == "female":
            female_groups.add("web")
        else:
            male_groups.add("web")
        evidence_lines.append(f"web:{web_gender}")

    if female_groups and not male_groups:
        confidence = _confidence_from_groups(female_groups)
        return GenderEvidenceSummary(
            inferred_gender="female",
            confidence=confidence,
            allow_gendered_positioning=confidence in {"medium", "strong"},
            rationale=_build_rationale("female", female_groups, product_family),
            evidence_lines=evidence_lines,
        )
    if male_groups and not female_groups:
        confidence = _confidence_from_groups(male_groups)
        return GenderEvidenceSummary(
            inferred_gender="male",
            confidence=confidence,
            allow_gendered_positioning=confidence in {"medium", "strong"},
            rationale=_build_rationale("male", male_groups, product_family),
            evidence_lines=evidence_lines,
        )

    return GenderEvidenceSummary(
        inferred_gender="neutral",
        confidence="weak",
        allow_gendered_positioning=False,
        rationale="当前商品缺少稳定单向的性别证据，或多源证据相互冲突，应保持中性定位。",
        evidence_lines=evidence_lines,
    )


def _direct_product_gender(
    *,
    product_title: str,
    product_family: str,
    core_functions: list[str],
    visual_features: list[str],
    selling_points_raw: list[str],
) -> str | None:
    product_text = " ".join(
        [
            product_title,
            *core_functions[:4],
            *visual_features[:4],
            *selling_points_raw[:4],
        ]
    )
    signature = infer_signature_from_text(text=product_text, family_hint=product_family)
    if signature.gender:
        return signature.gender
    if product_family in {"skirt", "dress"}:
        return "female"
    return None


def _collect_group_gender(texts: list[str]) -> str | None:
    female_hits = 0
    male_hits = 0
    for text in texts:
        if not text:
            continue
        gender = infer_signature_from_text(text=text).gender
        if gender == "female":
            female_hits += 1
        elif gender == "male":
            male_hits += 1
    if female_hits and not male_hits:
        return "female"
    if male_hits and not female_hits:
        return "male"
    return None


def _confidence_from_groups(groups: set[str]) -> str:
    if "product" in groups:
        return "strong"
    if len(groups) >= 2:
        return "medium"
    return "weak"


def _build_rationale(gender: str, groups: set[str], product_family: str) -> str:
    if "product" in groups:
        if product_family in {"skirt", "dress"}:
            return "商品主品类本身带有稳定的女性服饰语义，可直接作为性别定位证据。"
        return "商品标题、视觉或核心描述本身已提供直接性别锚点，可作为稳定定位证据。"
    group_text = "、".join(sorted(groups))
    return f"当前商品本身没有直接性别字段，但 {group_text} 两类及以上外部证据同向指向 {gender}，可上升为定位。"
