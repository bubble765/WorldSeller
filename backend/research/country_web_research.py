from __future__ import annotations

import logging
import re
from collections import Counter

from backend.config import settings
from backend.research.compressor import summarize_search_bundle
from backend.research.schemas import CountryWebResearchBundle, SearchCompressionInput, WebSearchItem
from backend.research.web_search_client import search_web
from backend.utils.product_facets import normalize_text_seed

logger = logging.getLogger(__name__)

BASE_CERTIFICATION_PATTERNS = [
    "OEKO-TEX",
    "JIS",
    "REACH",
    "bluesign",
    "PFAS-free",
]
BASE_CLAIM_PATTERNS = [
    "waterproof",
    "water repellent",
    "windproof",
    "breathable",
    "quick dry",
    "packable",
    "lightweight",
    "durable",
    "abrasion resistant",
    "washable",
]
BASE_KEYWORD_PATTERNS = [
    "size chart",
    "material composition",
    "breathable",
    "waterproof",
    "windproof",
    "lightweight",
    "packable",
    "durable",
    "washable",
    "zipper",
]

FUNCTION_SIGNAL_MAP: dict[str, dict[str, list[str]]] = {
    "uv_protection": {
        "certifications": ["UV Standard 801", "AATCC 183", "UPF 50+"],
        "claims": ["UV protection", "UV-Schutz", "UVカット", "Sonnenschutz"],
        "keywords": ["UPF 50+", "UVカット", "Sonnenschutz"],
    },
    "cool_touch": {
        "certifications": ["Q-MAX"],
        "claims": ["cool-touch", "cooling"],
        "keywords": ["接触冷感", "cool-touch"],
    },
    "quick_dry": {
        "certifications": [],
        "claims": ["quick dry"],
        "keywords": ["quick dry"],
    },
    "wash_durability": {
        "certifications": [],
        "claims": ["wash durability"],
        "keywords": ["洗濯", "washable"],
    },
    "breathable": {
        "certifications": [],
        "claims": ["breathable", "atmungsaktiv"],
        "keywords": ["atmungsaktiv", "breathable"],
    },
    "waterproof": {
        "certifications": [],
        "claims": ["waterproof"],
        "keywords": ["waterproof"],
    },
    "water_repellent": {
        "certifications": [],
        "claims": ["water repellent"],
        "keywords": ["water repellent"],
    },
    "windproof": {
        "certifications": [],
        "claims": ["windproof"],
        "keywords": ["windproof"],
    },
    "abrasion_resistant": {
        "certifications": [],
        "claims": ["abrasion resistant"],
        "keywords": ["abrasion resistant"],
    },
    "packable": {
        "certifications": [],
        "claims": ["packable"],
        "keywords": ["packable"],
    },
}


async def run_country_web_research(
    *,
    market: str,
    language: str,
    product_title: str,
    product_family: str,
    function_tags: list[str],
    use_case_tags: list[str],
) -> CountryWebResearchBundle:
    query_map = build_country_search_queries(
        market=market,
        language=language,
        product_title=product_title,
        product_family=product_family,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
    )

    trend_results: list[WebSearchItem] = []
    policy_results: list[WebSearchItem] = []
    consumer_results: list[WebSearchItem] = []

    for query in query_map["trend"]:
        trend_results.extend(
            await search_web(
                query=query,
                market=market,
                language=language,
                search_type="trend",
                max_results=settings.WEB_SEARCH_MAX_RESULTS_PER_QUERY,
            )
        )
    for query in query_map["policy"]:
        policy_results.extend(
            await search_web(
                query=query,
                market=market,
                language=language,
                search_type="policy",
                max_results=settings.WEB_SEARCH_MAX_RESULTS_PER_QUERY,
            )
        )
    for query in query_map["consumer_phrase"]:
        consumer_results.extend(
            await search_web(
                query=query,
                market=market,
                language=language,
                search_type="consumer_phrase",
                max_results=settings.WEB_SEARCH_MAX_RESULTS_PER_QUERY,
            )
        )

    trend_results = dedupe_search_results(trend_results)
    policy_results = dedupe_search_results(policy_results)
    consumer_results = dedupe_search_results(consumer_results)

    top_keywords, top_certifications, top_claims = extract_search_signals(
        trend_results + policy_results + consumer_results,
        function_tags=function_tags,
    )

    if not (trend_results or policy_results or consumer_results):
        return CountryWebResearchBundle(
            market=market,
            queries=[*query_map["trend"], *query_map["policy"], *query_map["consumer_phrase"]],
        )

    compression_input = SearchCompressionInput(
        market=market,
        language=language,
        product_family=product_family,
        function_tags=function_tags,
        use_case_tags=use_case_tags,
        trend_results=trend_results[:2],
        policy_results=policy_results[:2],
        consumer_results=consumer_results[:2],
        top_keywords=top_keywords,
        top_certifications=top_certifications,
        top_claims=top_claims,
    )
    summary = await summarize_search_bundle(compression_input)
    return CountryWebResearchBundle(
        market=market,
        queries=[*query_map["trend"], *query_map["policy"], *query_map["consumer_phrase"]],
        trend_results=trend_results,
        policy_results=policy_results,
        consumer_results=consumer_results,
        top_keywords=top_keywords,
        top_certifications=top_certifications,
        top_claims=top_claims,
        trend_summary_lines=summary.trend_summary_lines,
        policy_summary_lines=summary.policy_summary_lines,
        consumer_phrase_lines=summary.consumer_phrase_lines,
        search_confidence=summary.search_confidence,
    )


def build_country_search_queries(
    *,
    market: str,
    language: str,
    product_title: str,
    product_family: str,
    function_tags: list[str],
    use_case_tags: list[str],
) -> dict[str, list[str]]:
    family = product_family or "apparel"
    title_seed = _build_product_title_seed(product_title)
    function_part = " ".join(tag.replace("_", " ") for tag in function_tags[:2])
    use_case_part = " ".join(tag.replace("_", " ") for tag in use_case_tags[:2])
    consumer_seed = " ".join(part for part in [title_seed, family, use_case_part] if part).strip() or family
    policy_seed = " ".join(part for part in [family, function_part] if part).strip() or family
    return {
        "trend": [f"{market} {title_seed} {family} {function_part} {use_case_part} trend".strip()],
        "policy": [f"{market} {policy_seed} claim regulation".strip()],
        "consumer_phrase": [f"{market} {consumer_seed} Amazon".strip()],
    }


def dedupe_search_results(items: list[WebSearchItem]) -> list[WebSearchItem]:
    deduped: list[WebSearchItem] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    domain_counts: dict[str, int] = {}
    for item in items:
        url_key = item.url.strip().lower()
        title_key = _normalize_key(item.title)
        if not url_key or url_key in seen_urls or title_key in seen_titles:
            continue
        domain_key = item.source_domain or "unknown"
        if domain_counts.get(domain_key, 0) >= 2:
            continue
        seen_urls.add(url_key)
        seen_titles.add(title_key)
        domain_counts[domain_key] = domain_counts.get(domain_key, 0) + 1
        deduped.append(item)
    return deduped


def extract_search_signals(items: list[WebSearchItem], *, function_tags: list[str]) -> tuple[list[str], list[str], list[str]]:
    joined_text = "\n".join(f"{item.title}\n{item.snippet}" for item in items)
    certifications, claims, keyword_patterns = _build_search_signal_patterns(function_tags=function_tags)
    certifications = [pattern for pattern in certifications if pattern.lower() in joined_text.lower()]
    claims = [pattern for pattern in claims if pattern.lower() in joined_text.lower()]

    keyword_counter: Counter[str] = Counter()
    for pattern in keyword_patterns:
        if pattern.lower() in joined_text.lower():
            keyword_counter[pattern] += joined_text.lower().count(pattern.lower())
    for token in re.findall(r"[A-Za-z][A-Za-z\-\+]{2,}|[\u3040-\u30ff\u4e00-\u9fff]{2,}", joined_text):
        normalized = token.strip()
        if len(normalized) < 3:
            continue
        if normalized.lower() in {"amazon", "google", "market", "trend", "policy"}:
            continue
        keyword_counter[normalized] += 1

    top_keywords = [item for item, _ in keyword_counter.most_common(8)]
    return top_keywords, certifications[:5], claims[:6]


def _build_search_signal_patterns(*, function_tags: list[str]) -> tuple[list[str], list[str], list[str]]:
    certifications = list(BASE_CERTIFICATION_PATTERNS)
    claims = list(BASE_CLAIM_PATTERNS)
    keywords = list(BASE_KEYWORD_PATTERNS)
    for tag in function_tags:
        meta = FUNCTION_SIGNAL_MAP.get(str(tag))
        if not meta:
            continue
        certifications.extend(meta.get("certifications", []))
        claims.extend(meta.get("claims", []))
        keywords.extend(meta.get("keywords", []))
    return _dedupe_preserve_order(certifications), _dedupe_preserve_order(claims), _dedupe_preserve_order(keywords)


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _normalize_key(value: str) -> str:
    return " ".join((value or "").strip().lower().split())


def _build_product_title_seed(product_title: str) -> str:
    seed = normalize_text_seed(product_title, limit=6)
    tokens = []
    for token in seed.split():
        if token.lower() in {"and", "with", "for", "the", "a", "an"}:
            continue
        tokens.append(token)
        if len(tokens) >= 4:
            break
    return " ".join(tokens)
