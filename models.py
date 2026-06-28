"""Data models for the Agentic Intelligence Engine."""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_DEVELOPMENTS_TO_ANALYZE = 15
ARTICLES_PER_QUERY = 5

APPROVED_THEMES: tuple[str, ...] = (
    "stablecoins",
    "agentic-payments",
    "tokenized-deposits",
    "payments",
    "cross-border",
    "treasury",
    "settlement",
    "regulation",
    "orchestration",
    "embedded-finance",
    "marketplaces",
    "issuing",
    "acquiring",
    "merchant-payments",
    "B2B-payments",
    "wallets",
    "digital-assets",
    "AI-commerce",
    "compliance",
    "identity",
    "risk",
)


@dataclass
class Development:
    title: str
    link: str
    source: str
    published: str
    summary: str


@dataclass
class SignificanceScore:
    """Free, heuristic significance score computed before any API call.

    Used to rank "top developments discovered" and to decide which
    developments are worth spending an analysis call on. Entirely
    deterministic — no model involved, so it costs nothing and is
    always reproducible run to run.
    """

    total: float
    matched_source: bool
    matched_keywords: list[str] = field(default_factory=list)
    recency_bonus: float = 0.0


@dataclass
class StakeholderImpact:
    stakeholder: str
    why: str
    impact: str


@dataclass
class Analysis:
    summary: str
    winners: list[StakeholderImpact] = field(default_factory=list)
    losers: list[StakeholderImpact] = field(default_factory=list)
    forecast_horizon: str = ""
    why_it_matters: str = ""
    second_order: str = ""
    post_potential: str = "skip"
    themes: list[str] = field(default_factory=list)
    signal_strength: int = 1
    article_angle: str = ""
    product_opportunity: str = ""
    prediction: str = ""
    included_because: str = ""


@dataclass
class IngestionResult:
    developments: list[Development]
    total_queries: int
    articles_fetched: int
    unique_after_dedup: int
