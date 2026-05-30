from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

from backend.config import settings
from backend.research.schemas import WebSearchItem

logger = logging.getLogger(__name__)

MAX_TITLE_CHARS = 120
MAX_SNIPPET_CHARS = 220


async def search_web(
    *,
    query: str,
    market: str,
    language: str,
    search_type: str,
    max_results: int,
) -> list[WebSearchItem]:
    if not settings.WEB_SEARCH_API_KEY:
        return []
    if settings.WEB_SEARCH_PROVIDER != "serper":
        logger.warning("Unsupported WEB_SEARCH_PROVIDER=%s", settings.WEB_SEARCH_PROVIDER)
        return []

    try:
        async with httpx.AsyncClient(timeout=settings.WEB_SEARCH_TIMEOUT_SECONDS) as client:
            response = await client.post(
                "https://google.serper.dev/search",
                headers={
                    "X-API-KEY": settings.WEB_SEARCH_API_KEY,
                    "Content-Type": "application/json",
                },
                json={
                    "q": query,
                    "gl": _market_to_gl(market),
                    "hl": _language_to_hl(language),
                    "num": max(1, min(max_results, settings.WEB_SEARCH_MAX_RESULTS_PER_QUERY)),
                },
            )
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        logger.warning("[%s] web search failed for query=%s: %s", market, query, exc)
        return []

    items: list[WebSearchItem] = []
    for row in payload.get("organic", [])[:max_results]:
        link = _compact_text(str(row.get("link", "")))
        title = _truncate(_compact_text(str(row.get("title", ""))), MAX_TITLE_CHARS)
        snippet = _truncate(_compact_text(str(row.get("snippet", ""))), MAX_SNIPPET_CHARS)
        if not link or not title:
            continue
        domain = _extract_domain(link)
        items.append(
            WebSearchItem(
                query=query,
                market=market,
                language=language,
                title=title,
                snippet=snippet,
                url=link,
                source_domain=domain,
                source_type=_classify_source_type(domain),
                search_type=search_type,
            )
        )
    return items


def _market_to_gl(market: str) -> str:
    mapping = {
        "Japan": "jp",
        "Germany": "de",
        "France": "fr",
        "US": "us",
        "GCC": "ae",
    }
    return mapping.get(market, "us")


def _language_to_hl(language: str) -> str:
    value = (language or "en").strip().lower()
    if value.startswith("ja"):
        return "ja"
    if value.startswith("de"):
        return "de"
    if value.startswith("fr"):
        return "fr"
    if value.startswith("ar"):
        return "ar"
    return "en"


def _extract_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def _classify_source_type(domain: str) -> str:
    if not domain:
        return "other"
    if any(token in domain for token in ("amazon.", "rakuten.", "zalando.", "etsy.", "shop")):
        return "marketplace"
    if any(token in domain for token in (".gov", ".go.jp", "europa.eu", "amazon.de/help", "amazon.co.jp/help")):
        return "official"
    if any(token in domain for token in ("reddit.", "quora.", "forum")):
        return "community"
    if any(token in domain for token in ("news", "blog", "magazine", "media")):
        return "media"
    return "other"


def _compact_text(value: str) -> str:
    return " ".join((value or "").split())


def _truncate(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 1].rstrip() + "…"
