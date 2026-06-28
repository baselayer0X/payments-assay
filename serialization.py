"""JSON serialization for briefs and historical analytics."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from models import Analysis, Development, StakeholderImpact


def format_date_slug(generated_at: datetime) -> str:
    """Return a human-readable date slug such as June_28_2026."""
    return f"{generated_at.strftime('%B')}_{generated_at.day}_{generated_at.year}"


def format_archive_slug(generated_at: datetime) -> str:
    """Return a human-readable archive slug such as June_28_2026_091530."""
    return f"{format_date_slug(generated_at)}_{generated_at.strftime('%H%M%S')}"


def report_paths(
    project_root: Path,
    reports_dir: Path,
    generated_at: datetime,
) -> tuple[Path, Path, Path, Path]:
    """Return daily and archived report paths for TXT and JSON outputs."""
    date_slug = format_date_slug(generated_at)
    daily_txt = project_root / f"daily_brief_{date_slug}.txt"
    daily_json = project_root / f"daily_brief_{date_slug}.json"

    archive_slug = format_archive_slug(generated_at)
    archived_txt = reports_dir / f"brief_{archive_slug}.txt"
    archived_json = reports_dir / f"brief_{archive_slug}.json"

    return daily_txt, daily_json, archived_txt, archived_json


def _stakeholder_to_dict(item: StakeholderImpact) -> dict[str, str]:
    return {
        "stakeholder": item.stakeholder,
        "why": item.why,
        "impact": item.impact,
    }


def _stakeholder_from_dict(data: dict[str, Any]) -> StakeholderImpact:
    return StakeholderImpact(
        stakeholder=str(data.get("stakeholder", "")),
        why=str(data.get("why", "")),
        impact=str(data.get("impact", "")),
    )


def development_to_dict(development: Development) -> dict[str, str]:
    return {
        "title": development.title,
        "link": development.link,
        "source": development.source,
        "published": development.published,
        "summary": development.summary,
    }


def development_from_dict(data: dict[str, Any]) -> Development:
    return Development(
        title=str(data.get("title", "")),
        link=str(data.get("link", "")),
        source=str(data.get("source", "")),
        published=str(data.get("published", "")),
        summary=str(data.get("summary", "")),
    )


def analysis_to_dict(analysis: Analysis) -> dict[str, Any]:
    return {
        "summary": analysis.summary,
        "why_it_matters": analysis.why_it_matters,
        "signal_strength": analysis.signal_strength,
        "article_angle": analysis.article_angle,
        "product_opportunity": analysis.product_opportunity,
        "prediction": analysis.prediction,
        "forecast_horizon": analysis.forecast_horizon,
        "second_order": analysis.second_order,
        "post_potential": analysis.post_potential,
        "themes": list(analysis.themes),
        "winners": [_stakeholder_to_dict(item) for item in analysis.winners],
        "losers": [_stakeholder_to_dict(item) for item in analysis.losers],
        "included_because": analysis.included_because,
    }


def _parse_signal_strength(raw: Any) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 1
    return max(1, min(10, value))


def analysis_from_dict(data: dict[str, Any]) -> Analysis:
    winners_raw = data.get("winners") or []
    losers_raw = data.get("losers") or []
    themes_raw = data.get("themes") or []

    # Older archives may carry a "what_happened" key from a prior schema
    # version. It's no longer modeled (merged into "summary"), so it's
    # simply not read back — the raw JSON file on disk is untouched.
    return Analysis(
        summary=str(data.get("summary", "")),
        winners=[
            _stakeholder_from_dict(item)
            for item in winners_raw
            if isinstance(item, dict)
        ],
        losers=[
            _stakeholder_from_dict(item)
            for item in losers_raw
            if isinstance(item, dict)
        ],
        forecast_horizon=str(data.get("forecast_horizon", "")),
        why_it_matters=str(data.get("why_it_matters", "")),
        second_order=str(data.get("second_order", "")),
        post_potential=str(data.get("post_potential", "skip")),
        themes=[str(theme) for theme in themes_raw if isinstance(theme, str)],
        signal_strength=_parse_signal_strength(data.get("signal_strength", 1)),
        article_angle=str(data.get("article_angle", "")),
        product_opportunity=str(data.get("product_opportunity", "")),
        prediction=str(data.get("prediction", "")),
        included_because=str(data.get("included_because", "")),
    )


def brief_to_dict(
    items: list[tuple[Development, Analysis]],
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    timestamp = generated_at or datetime.now(timezone.utc)
    return {
        "generated_at": timestamp.isoformat(),
        "developments_analyzed": len(items),
        "items": [
            {
                "development": development_to_dict(development),
                "analysis": analysis_to_dict(analysis),
            }
            for development, analysis in items
        ],
    }


def brief_from_dict(data: dict[str, Any]) -> tuple[list[tuple[Development, Analysis]], datetime | None]:
    generated_at: datetime | None = None
    raw_timestamp = data.get("generated_at")
    if isinstance(raw_timestamp, str):
        try:
            generated_at = datetime.fromisoformat(raw_timestamp)
        except ValueError:
            generated_at = None

    items: list[tuple[Development, Analysis]] = []
    for entry in data.get("items") or []:
        if not isinstance(entry, dict):
            continue
        development_data = entry.get("development")
        analysis_data = entry.get("analysis")
        if not isinstance(development_data, dict) or not isinstance(analysis_data, dict):
            continue
        items.append(
            (
                development_from_dict(development_data),
                analysis_from_dict(analysis_data),
            )
        )

    return items, generated_at


def save_brief_json(
    path: Path,
    items: list[tuple[Development, Analysis]],
    generated_at: datetime | None = None,
) -> None:
    payload = brief_to_dict(items, generated_at=generated_at)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_brief_json(path: Path) -> tuple[list[tuple[Development, Analysis]], datetime | None]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return brief_from_dict(data)
