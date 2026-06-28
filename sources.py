"""RSS source ingestion, deduplication, and free significance ranking."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import feedparser
import requests

from models import ARTICLES_PER_QUERY, Development, IngestionResult, SignificanceScore

SEARCH_TERMS = [
    "Stripe Payments",
    "Stripe Agentic commerce",
    "Adyen Agentic",
    "Adyen stablecoins",
    "Circle USDC",
    "Visa stablecoin",
    "Visa B2B stablecoin",
    "stablecoins payments",
    "tokenized deposits",
    "agentic payments",
    "AI agents payments",
]

REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "Assay/1.0"

# --- Age cutoff --------------------------------------------------------------
# A trusted-source bonus alone (+3.0) can outweigh a fully decayed recency
# bonus, letting months-old evergreen content back into what's supposed to
# be a weekly "what's new" brief. This is a hard floor underneath the
# heuristic score, applied before scoring even runs — not a soft decay.

MAX_DEVELOPMENT_AGE_DAYS = 12


def _age_in_days(published: str) -> float | None:
    """Return age in days, or None if the date can't be parsed."""
    if not published:
        return None
    try:
        published_at = parsedate_to_datetime(published)
    except (TypeError, ValueError, OverflowError):
        return None

    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)

    return (datetime.now(timezone.utc) - published_at).total_seconds() / 86400.0


def filter_by_age(
    developments: list[Development],
    max_age_days: float = MAX_DEVELOPMENT_AGE_DAYS,
) -> list[Development]:
    """Drop developments older than max_age_days before any scoring happens.

    Unparseable dates are kept rather than dropped — better to risk
    including a stale item than silently lose one to a malformed date.
    """
    kept: list[Development] = []
    for development in developments:
        age_days = _age_in_days(development.published)
        if age_days is None or age_days <= max_age_days:
            kept.append(development)
    return kept


# --- Free significance ranking ---------------------------------------------
# Heuristic only — no API call. Used to (1) decide which developments are
# worth spending an analysis call on, and (2) order "top developments
# discovered" in the ingestion summary, replacing raw RSS order.

TRUSTED_SOURCES: frozenset[str] = frozenset(
    {
        "reuters",
        "financial times",
        "bloomberg",
        "wsj",
        "the wall street journal",
        "coindesk",
        "the block",
        "american banker",
        "ledger insights",
    }
)

# Squished (alphanumeric-only) versions catch domain-style source names
# that Google News sometimes returns instead of the human-readable
# publication name — e.g. "ledgerinsights.com" instead of "Ledger Insights".
_TRUSTED_SOURCES_SQUISHED: frozenset[str] = frozenset(
    re.sub(r"[^a-z0-9]", "", name) for name in TRUSTED_SOURCES
)

SIGNIFICANCE_KEYWORDS: tuple[str, ...] = (
    "launch",
    "pilot",
    "partnership",
    "acquisition",
    "settlement",
    "stablecoin",
    "stablecoins",
    "tokenized deposit",
    "tokenized deposits",
    "treasury",
    "infrastructure",
    "regulation",
    "ai agent",
    "ai agents",
    "embedded finance",
    "expands",
)

TRUSTED_SOURCE_BONUS = 3.0
KEYWORD_BONUS = 1.0
MAX_RECENCY_BONUS = 3.0
RECENCY_HALF_LIFE_HOURS = 24.0


def _matches_trusted_source(source: str) -> bool:
    """True if source is a known trusted outlet — by name or bare domain."""
    source_key = source.strip().casefold()
    if any(trusted in source_key for trusted in TRUSTED_SOURCES):
        return True

    squished_source = re.sub(r"[^a-z0-9]", "", source_key)
    return any(squished in squished_source for squished in _TRUSTED_SOURCES_SQUISHED)


def _recency_bonus(published: str) -> float:
    """Exponential decay bonus — newer items score higher, halving every 24h."""
    age_days = _age_in_days(published)
    if age_days is None:
        return 0.0

    hours_old = max(age_days * 24.0, 0.0)
    return MAX_RECENCY_BONUS * (0.5 ** (hours_old / RECENCY_HALF_LIFE_HOURS))


def score_development_significance(development: Development) -> SignificanceScore:
    """Score a development using free heuristics only — no model call.

    Signals: trusted-source bonus, keyword bonus, recency bonus.
    """
    matched_source = _matches_trusted_source(development.source)

    haystack = f"{development.title} {development.summary}".casefold()
    matched_keywords = [kw for kw in SIGNIFICANCE_KEYWORDS if kw in haystack]

    recency_bonus = _recency_bonus(development.published)

    total = (
        (TRUSTED_SOURCE_BONUS if matched_source else 0.0)
        + (KEYWORD_BONUS * len(matched_keywords))
        + recency_bonus
    )

    return SignificanceScore(
        total=total,
        matched_source=matched_source,
        matched_keywords=matched_keywords,
        recency_bonus=recency_bonus,
    )


def describe_inclusion(score: SignificanceScore) -> str:
    """One deterministic sentence explaining why a development made the cut.

    Generated from the heuristic score directly — never by the model — so
    it costs nothing and can't assert a reason that isn't real.
    """
    reasons: list[str] = []
    if score.matched_source:
        reasons.append("trusted source")
    if score.matched_keywords:
        shown = ", ".join(score.matched_keywords[:3])
        reasons.append(f"matched keywords ({shown})")
    if score.recency_bonus >= 1.0:
        reasons.append("recently published")

    if not reasons:
        return "Included as part of this run's most recent unique developments."
    return "Selected for: " + "; ".join(reasons) + "."


def sort_by_significance_desc(
    scored: list[tuple[Development, SignificanceScore]]
) -> list[tuple[Development, SignificanceScore]]:
    """Sort scored developments by significance, highest first."""
    return sorted(scored, key=lambda pair: pair[1].total, reverse=True)


# --- RSS ingestion -----------------------------------------------------------


def published_sort_key(development: Development) -> float:
    """Return a sortable timestamp; unparseable dates sort last."""
    if not development.published:
        return float("-inf")

    try:
        return parsedate_to_datetime(development.published).timestamp()
    except (TypeError, ValueError, OverflowError):
        return float("-inf")


def sort_by_published_desc(developments: list[Development]) -> list[Development]:
    """Sort developments by publication date, most recent first."""
    return sorted(developments, key=published_sort_key, reverse=True)


def _google_news_rss_url(query: str) -> str:
    encoded = quote_plus(query)
    return f"https://news.google.com/rss/search?q={encoded}"


def _normalize_entry(entry: dict, fallback_source: str) -> Development:
    title = entry.get("title", "").strip()
    # Preserve the RSS entry link verbatim — never generate or modify article URLs.
    link = entry.get("link", "").strip()
    published = entry.get("published", entry.get("updated", "")).strip()
    summary = entry.get("summary", entry.get("description", "")).strip()

    source = fallback_source
    if " - " in title:
        parts = title.rsplit(" - ", 1)
        if len(parts) == 2 and parts[1].strip():
            source = parts[1].strip()
            title = parts[0].strip()

    return Development(
        title=title,
        link=link,
        source=source,
        published=published,
        summary=summary,
    )


def _fetch_feed(query: str) -> list[Development]:
    url = _google_news_rss_url(query)
    response = requests.get(
        url,
        timeout=REQUEST_TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()

    parsed = feedparser.parse(response.content)
    developments: list[Development] = []

    for entry in parsed.entries[:ARTICLES_PER_QUERY]:
        developments.append(_normalize_entry(entry, fallback_source=query))

    return developments


def fetch_developments() -> IngestionResult:
    """Fetch, normalize, and deduplicate developments from Google News RSS feeds."""
    seen_titles: set[str] = set()
    developments: list[Development] = []
    articles_fetched = 0

    for query in SEARCH_TERMS:
        try:
            batch = _fetch_feed(query)
        except requests.RequestException:
            continue

        articles_fetched += len(batch)

        for development in batch:
            key = development.title.casefold()
            if not key or key in seen_titles:
                continue
            seen_titles.add(key)
            developments.append(development)

    return IngestionResult(
        developments=sort_by_published_desc(developments),
        total_queries=len(SEARCH_TERMS),
        articles_fetched=articles_fetched,
        unique_after_dedup=len(developments),
    )


def get_developments() -> list[Development]:
    """Return deduplicated developments from live RSS feeds."""
    return fetch_developments().developments


def get_test_developments() -> list[Development]:
    """Return exactly three hardcoded developments for smoke testing."""
    return [
        Development(
            title="Stripe launches agentic checkout API for autonomous AI agents",
            link="https://example.com/stripe-agentic-checkout",
            source="TechCrunch",
            published="Sat, 27 Jun 2026 10:00:00 GMT",
            summary=(
                "Stripe unveiled a new API enabling AI agents to initiate and "
                "complete checkout flows with programmable spending limits."
            ),
        ),
        Development(
            title="Visa pilots stablecoin settlement for cross-border B2B payments",
            link="https://example.com/visa-stablecoin-settlement",
            source="Financial Times",
            published="Fri, 26 Jun 2026 14:30:00 GMT",
            summary=(
                "Visa is testing USDC-based settlement rails for selected "
                "corporate clients in Asia-Pacific corridors."
            ),
        ),
        Development(
            title="Adyen reports Q2 volume growth driven by marketplace expansion",
            link="https://example.com/adyen-q2-volumes",
            source="Reuters",
            published="Thu, 25 Jun 2026 09:15:00 GMT",
            summary=(
                "Adyen posted double-digit payment volume growth as enterprise "
                "marketplace clients scaled internationally."
            ),
        ),
    ]
