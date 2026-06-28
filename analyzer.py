"""OpenAI-powered analysis of payment and fintech developments."""

from __future__ import annotations

import json
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from models import APPROVED_THEMES, Analysis, Development, StakeholderImpact

load_dotenv()

MODEL = "gpt-5"
MAX_THEMES = 5
MIN_THEMES = 1
MIN_SIGNAL_STRENGTH = 1
MAX_SIGNAL_STRENGTH = 10
MAX_STAKEHOLDERS = 3
MAX_ARTICLE_ANGLE_WORDS = 20
MAX_SECOND_ORDER_WORDS = 75
MAX_PRODUCT_OPPORTUNITY_WORDS = 75
MAX_BUILD_AND_WRITE = 5

_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)
_APPROVED_THEME_SET = frozenset(APPROVED_THEMES)
_THEME_VOCABULARY = "\n".join(f"- {theme}" for theme in APPROVED_THEMES)
_NONE_SKIP_VARIANTS = {"none — skip", "none - skip"}

SYSTEM_PROMPT = """You are an expert payments strategist and fintech analyst. You love to hone in on second-order effects, the signal in the noise, the broader implications for the economy, where value will move towards, who will lose, who will win, and where opportunities will emerge.

Your expertise:
* payments infrastructure
* payouts
* stablecoins
* tokenized deposits
* agentic commerce
* agentic payments
* Stripe
* Adyen
* treasury infrastructure
* digital assets

Write tight and skimmable, like a Bloomberg Terminal note, not an essay. Every field should be readable in a few seconds.

Analyze the development. Return ONLY valid JSON matching the requested schema.

URL rules:
* Never generate, invent, or modify article URLs.
* Do not include URLs in any response field.
* The article link is provided for context only; it is stored separately and must not appear in your output."""

USER_PROMPT_TEMPLATE = """Analyze the following development.

Title: {title}
Source: {source}
Published: {published}
Summary: {summary}
Link: {link}

Return ONLY valid JSON with this schema:
{{
  "summary": "",
  "why_it_matters": "",
  "signal_strength": 1,
  "article_angle": "",
  "product_opportunity": "",
  "prediction": "",
  "forecast_horizon": "",
  "second_order": "",
  "post_potential": "",
  "themes": [],
  "winners": [
    {{
      "stakeholder": "",
      "why": "",
      "impact": ""
    }}
  ],
  "losers": [
    {{
      "stakeholder": "",
      "why": "",
      "impact": ""
    }}
  ]
}}

Rules for summary:
* One or two plain sentences. What happened, stated factually — no spin, no implications. Implications belong in why_it_matters and second_order, not here.

Rules for signal_strength:
* Return ONLY an integer from 1 to 10.
* 1-3: Commodity news. Little long-term importance.
* 4-6: Interesting development with limited ecosystem impact.
* 7-8: Meaningful strategic signal likely to influence market structure.
* 9-10: Major industry shift or foundational infrastructure change.

Rules for article_angle:
* A premium, opinionated article thesis suitable for Base Layer. Under {max_article_angle_words} words.
* Opinionated, non-obvious, reveals a hidden incentive. Avoid generic summaries.
* Should sound like a premium Substack headline, not a news headline.

Rules for product_opportunity:
* One concise B2B infrastructure/software opportunity. Under {max_product_opportunity_words} words.
* Think like a founder, not an analyst restating the news.
* If no meaningful opportunity exists return EXACTLY: "none"

Rules for prediction:
* One falsifiable prediction about the future.
* Must be specific, time-bounded, and falsifiable. Avoid vague statements.

Rules for second_order:
Return the non-consensus implication, under {max_second_order_words} words. Answer one of:
* whose margins move?
* who is not pricing this in?
* who should care but probably doesn't?

If no compelling second-order implication exists return EXACTLY: "none — skip"

Rules for post_potential — must be one of: skip, maybe, build-and-write
* build-and-write: Major strategic shift with strong Base Layer article potential.
* maybe: Interesting but requires additional evidence.
* skip: Commodity news.

Rules for winners / losers:
* At most {max_stakeholders} of each.
* Each entry needs a stakeholder name, why they're affected, and the expected magnitude of impact.
* Keep every field to one short clause — this is a terminal note, not a memo.

Do not return a URL field. Do not include the article link or any other URL in your JSON output.

Rules for themes:
* Return between {min_themes} and {max_themes} themes in the "themes" array.
* Select ONLY from this approved vocabulary:
{theme_vocabulary}
* Never invent new themes.
* Return the most strategically relevant themes for this development.

Example:
"themes": ["stablecoins", "cross-border", "settlement"]"""

# --- Batch reranker -----------------------------------------------------------
# The analysis above scores each development in isolation — same shape as an
# embedding similarity search, where every chunk is scored against the query
# alone, never against the other candidates. That's why post_potential keeps
# skewing toward build-and-write: nothing forces the model to compare items
# against each other. This second pass is the reranker — it looks at the
# whole shortlist together, the only place anything gets graded relative to
# the rest of the field instead of in a vacuum.

RERANK_SYSTEM_PROMPT = """You are re-ranking a batch of already-analyzed payments and fintech developments. Classify each one's post_potential RELATIVE TO THE OTHERS in this specific batch — not in isolation.

Most weeks should produce only a handful of genuine build-and-write opportunities. If you mark most items build-and-write, you have failed this task. Force real differentiation across the batch.

Return ONLY valid JSON matching the requested schema. No commentary."""

RERANK_USER_PROMPT_TEMPLATE = """Here are {count} developments from this week's batch, already analyzed individually. Re-classify each one's post_potential relative to the rest of THIS batch.

Guidance:
* build-and-write: reserve for the small handful that are genuinely the most distinctive or important items in this specific batch — not just "interesting" on their own.
* maybe: solid, but not standout against the rest of this batch.
* skip: commodity, redundant with a stronger item already in the batch, or low signal relative to the rest.

Items:
{items_block}

Return ONLY valid JSON with this schema:
{{
  "rankings": [
    {{"id": 0, "post_potential": ""}}
  ]
}}"""


def _get_client() -> OpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise Exception("OPENAI_API_KEY missing. Add it to .env")
    return OpenAI(api_key=api_key)


def _strip_urls(text: str) -> str:
    """Remove any URLs the model may have included in analysis text."""
    return _URL_PATTERN.sub("", text).strip()


def _truncate_words(text: str, max_words: int) -> str:
    """Defensive cap in case the model ignores the word-limit instruction."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",.;:") + "\u2026"


def _parse_signal_strength(raw: object) -> int:
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return MIN_SIGNAL_STRENGTH
    return max(MIN_SIGNAL_STRENGTH, min(MAX_SIGNAL_STRENGTH, value))


def _parse_themes(raw: list | None) -> list[str]:
    if not raw:
        return []

    themes: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        theme = item.strip()
        if theme not in _APPROVED_THEME_SET or theme in themes:
            continue
        themes.append(theme)
        if len(themes) >= MAX_THEMES:
            break

    return themes


def _parse_stakeholders(raw: list | None) -> list[StakeholderImpact]:
    if not raw:
        return []

    stakeholders: list[StakeholderImpact] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        stakeholders.append(
            StakeholderImpact(
                stakeholder=_strip_urls(str(item.get("stakeholder", "")).strip()),
                why=_strip_urls(str(item.get("why", "")).strip()),
                impact=_strip_urls(str(item.get("impact", "")).strip()),
            )
        )
        if len(stakeholders) >= MAX_STAKEHOLDERS:
            break

    return stakeholders


def _parse_analysis(payload: dict) -> Analysis:
    post_potential = str(payload.get("post_potential", "skip")).strip().lower()
    if post_potential not in {"skip", "maybe", "build-and-write"}:
        post_potential = "skip"

    second_order = _strip_urls(str(payload.get("second_order", "")).strip())
    if second_order.lower() not in _NONE_SKIP_VARIANTS:
        second_order = _truncate_words(second_order, MAX_SECOND_ORDER_WORDS)

    product_opportunity = _strip_urls(str(payload.get("product_opportunity", "")).strip())
    if product_opportunity.lower() != "none":
        product_opportunity = _truncate_words(
            product_opportunity, MAX_PRODUCT_OPPORTUNITY_WORDS
        )

    article_angle = _truncate_words(
        _strip_urls(str(payload.get("article_angle", "")).strip()),
        MAX_ARTICLE_ANGLE_WORDS,
    )

    return Analysis(
        summary=_strip_urls(str(payload.get("summary", "")).strip()),
        winners=_parse_stakeholders(payload.get("winners")),
        losers=_parse_stakeholders(payload.get("losers")),
        forecast_horizon=_strip_urls(str(payload.get("forecast_horizon", "")).strip()),
        why_it_matters=_strip_urls(str(payload.get("why_it_matters", "")).strip()),
        second_order=second_order,
        post_potential=post_potential,
        themes=_parse_themes(payload.get("themes")),
        signal_strength=_parse_signal_strength(payload.get("signal_strength", 1)),
        article_angle=article_angle,
        product_opportunity=product_opportunity,
        prediction=_strip_urls(str(payload.get("prediction", "")).strip()),
    )


def analyze_development(development: Development) -> Analysis:
    """Analyze a single development and return structured strategic insights."""
    client = _get_client()

    response = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": USER_PROMPT_TEMPLATE.format(
                    title=development.title,
                    source=development.source,
                    published=development.published,
                    summary=development.summary,
                    link=development.link,
                    min_themes=MIN_THEMES,
                    max_themes=MAX_THEMES,
                    theme_vocabulary=_THEME_VOCABULARY,
                    max_article_angle_words=MAX_ARTICLE_ANGLE_WORDS,
                    max_second_order_words=MAX_SECOND_ORDER_WORDS,
                    max_product_opportunity_words=MAX_PRODUCT_OPPORTUNITY_WORDS,
                    max_stakeholders=MAX_STAKEHOLDERS,
                ),
            },
        ],
    )

    content = response.choices[0].message.content
    if not content:
        raise ValueError("OpenAI returned an empty analysis response.")

    payload = json.loads(content)
    return _parse_analysis(payload)


def _build_rerank_items_block(items: list[tuple[Development, Analysis]]) -> str:
    blocks: list[str] = []
    for index, (development, analysis) in enumerate(items):
        blocks.append(
            f"[{index}] Title: {development.title}\n"
            f"    Summary: {analysis.summary}\n"
            f"    Signal Strength: {analysis.signal_strength}/10\n"
            f"    Article Angle: {analysis.article_angle}"
        )
    return "\n\n".join(blocks)


def _parse_rerank_response(content: str, total: int) -> dict[int, str]:
    try:
        payload = json.loads(content)
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}

    rankings = payload.get("rankings") if isinstance(payload, dict) else None
    if not isinstance(rankings, list):
        return {}

    result: dict[int, str] = {}
    for entry in rankings:
        if not isinstance(entry, dict):
            continue
        try:
            item_id = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        if not (0 <= item_id < total):
            continue
        post_potential = str(entry.get("post_potential", "")).strip().lower()
        if post_potential in {"skip", "maybe", "build-and-write"}:
            result[item_id] = post_potential

    return result


def _enforce_build_and_write_cap(
    items: list[tuple[Development, Analysis]],
    max_build_and_write: int = MAX_BUILD_AND_WRITE,
) -> None:
    """Deterministic backstop: cap build-and-write at N, keeping the highest
    signal_strength items. Demotes overflow to 'maybe', not 'skip' — a
    code-level cap shouldn't impose the strongest demotion on its own.
    """
    flagged = [
        analysis for _, analysis in items if analysis.post_potential == "build-and-write"
    ]
    if len(flagged) <= max_build_and_write:
        return

    flagged.sort(key=lambda analysis: analysis.signal_strength, reverse=True)
    for analysis in flagged[max_build_and_write:]:
        analysis.post_potential = "maybe"


def rerank_post_potential(
    items: list[tuple[Development, Analysis]],
) -> list[tuple[Development, Analysis]]:
    """Second pass: re-classify post_potential relative to the whole batch.

    The per-item analysis above grades every development alone — it has no
    way to know if 13 other items this week looked just as strong. This pass
    sends the whole shortlist back in one call so the model can actually
    compare candidates against each other, then a deterministic cap backs
    it up in case the model still grades generously.
    """
    if len(items) <= 1:
        return items

    client = _get_client()
    items_block = _build_rerank_items_block(items)

    response = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": RERANK_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": RERANK_USER_PROMPT_TEMPLATE.format(
                    count=len(items),
                    items_block=items_block,
                ),
            },
        ],
    )

    content = response.choices[0].message.content
    rankings = _parse_rerank_response(content, total=len(items)) if content else {}

    for index, (_, analysis) in enumerate(items):
        if index in rankings:
            analysis.post_potential = rankings[index]

    _enforce_build_and_write_cap(items)
    return items
