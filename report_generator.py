"""Plain-text report generation for analyzed developments."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from models import Analysis, Development, StakeholderImpact

SECTION_ORDER = ("build-and-write", "maybe", "skip")
SECTION_HEADERS = {
    "build-and-write": "# BUILD AND WRITE",
    "maybe": "# MAYBE",
    "skip": "# SKIP",
}
SUMMARY_DIVIDER = "=" * 50
TOP_THEME_COUNT = 5


def _format_stakeholders(stakeholders: list[StakeholderImpact]) -> str:
    if not stakeholders:
        return "  (none identified)"

    lines: list[str] = []
    for item in stakeholders:
        lines.append(f"  - {item.stakeholder}: {item.why} ({item.impact})")
    return "\n".join(lines)


def _format_themes(themes: list[str]) -> str:
    if not themes:
        return "(none assigned)"
    return ", ".join(themes)


def _aggregate_theme_counts(items: list[tuple[Development, Analysis]]) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    for _, analysis in items:
        for theme in analysis.themes:
            counts[theme] += 1
    return counts.most_common(TOP_THEME_COUNT)


def _average_signal_strength(items: list[tuple[Development, Analysis]]) -> float:
    if not items:
        return 0.0
    total = sum(analysis.signal_strength for _, analysis in items)
    return total / len(items)


def _highest_signal_development(
    items: list[tuple[Development, Analysis]],
) -> tuple[Development, Analysis] | None:
    if not items:
        return None
    return max(items, key=lambda item: item[1].signal_strength)


def _count_build_and_write(items: list[tuple[Development, Analysis]]) -> int:
    return sum(1 for _, analysis in items if analysis.post_potential == "build-and-write")


def _format_daily_market_summary(items: list[tuple[Development, Analysis]]) -> list[str]:
    lines = [
        SUMMARY_DIVIDER,
        "DAILY MARKET SUMMARY",
        SUMMARY_DIVIDER,
        "",
        "Today's dominant themes:",
        "",
    ]

    top_themes = _aggregate_theme_counts(items)
    if not top_themes:
        lines.append("(no themes assigned)")
    else:
        for index, (theme, count) in enumerate(top_themes, start=1):
            lines.append(f"{index}. {theme} ({count})")

    average_signal = _average_signal_strength(items)
    highest_signal = _highest_signal_development(items)

    lines.extend(
        [
            "",
            f"Average Signal Strength: {average_signal:.1f}/10",
            "",
            "Highest Signal Development:",
            "",
        ]
    )

    if highest_signal is None:
        lines.append("(none)")
    else:
        development, _ = highest_signal
        lines.append(development.title)

    lines.extend(
        [
            "",
            f"Build-and-Write Opportunities: {_count_build_and_write(items)}",
            f"Total Developments: {len(items)}",
            "",
            SUMMARY_DIVIDER,
            "",
        ]
    )
    return lines


def _format_development(development: Development, analysis: Analysis) -> str:
    return (
        "---\n"
        f"Title: {development.title}\n"
        f"Source: {development.source}\n"
        f"Published: {development.published}\n"
        f"Themes: {_format_themes(analysis.themes)}\n"
        f"Signal Strength: {analysis.signal_strength}/10\n"
        f"Included Because: {analysis.included_because}\n"
        f"Summary: {analysis.summary}\n"
        f"Why It Matters: {analysis.why_it_matters}\n"
        f"Article Angle: {analysis.article_angle}\n"
        f"Who Wins:\n{_format_stakeholders(analysis.winners)}\n"
        f"Who Loses:\n{_format_stakeholders(analysis.losers)}\n"
        f"Second Order: {analysis.second_order}\n"
        f"Product Opportunity: {analysis.product_opportunity}\n"
        f"Prediction: {analysis.prediction}\n"
        f"Forecast Horizon: {analysis.forecast_horizon}\n"
        f"Blog Post Potential: {analysis.post_potential}\n"
        f"Original URL: {development.link}\n"
        "---"
    )


def generate_report(
    items: list[tuple[Development, Analysis]],
    generated_at: datetime | None = None,
) -> str:
    """Generate a grouped plain-text intelligence brief."""
    grouped: dict[str, list[tuple[Development, Analysis]]] = {
        key: [] for key in SECTION_ORDER
    }

    for development, analysis in items:
        bucket = analysis.post_potential
        if bucket not in grouped:
            bucket = "skip"
        grouped[bucket].append((development, analysis))

    # Sort within each group by signal strength, highest first.
    for bucket in grouped:
        grouped[bucket].sort(key=lambda pair: pair[1].signal_strength, reverse=True)

    lines = [*_format_daily_market_summary(items)]

    for section_key in SECTION_ORDER:
        section_items = grouped[section_key]
        lines.append(SECTION_HEADERS[section_key])
        lines.append("")

        if not section_items:
            lines.append("(no developments in this category)")
            lines.append("")
            continue

        for development, analysis in section_items:
            lines.append(_format_development(development, analysis))
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
