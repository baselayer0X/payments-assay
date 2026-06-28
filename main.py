"""Main workflow for Assay."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from analyzer import analyze_development, rerank_post_potential
from models import (
    MAX_DEVELOPMENTS_TO_ANALYZE,
    Analysis,
    Development,
    IngestionResult,
    SignificanceScore,
)
from report_generator import generate_report
from serialization import report_paths, save_brief_json
from sources import (
    describe_inclusion,
    fetch_developments,
    filter_by_age,
    get_test_developments,
    score_development_significance,
    sort_by_published_desc,
    sort_by_significance_desc,
)

PROJECT_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT_ROOT / "reports"
LOG_DIVIDER = "=" * 50
TOP_DISCOVERIES_COUNT = 3


def _print_ingestion_summary(
    mode: str,
    total_queries: int,
    articles_fetched: int,
    unique_after_dedup: int,
    top_developments: list[Development],
) -> None:
    print(LOG_DIVIDER)
    print("RSS INGESTION SUMMARY")
    print(LOG_DIVIDER)
    print()
    print(f"Mode: {mode}")
    print(f"Total search queries: {total_queries}")
    print(f"RSS articles fetched: {articles_fetched}")
    print(f"Unique developments after deduplication: {unique_after_dedup}")
    print()
    print("Top developments discovered (ranked by significance):")
    print()

    if not top_developments:
        print("(none)")
    else:
        for index, development in enumerate(top_developments, start=1):
            print(f"{index}. {development.title}")

    print()
    print(LOG_DIVIDER)
    print()


def _ingest(use_test_data: bool) -> IngestionResult:
    if use_test_data:
        developments = sort_by_published_desc(get_test_developments())
        return IngestionResult(
            developments=developments,
            total_queries=0,
            articles_fetched=len(developments),
            unique_after_dedup=len(developments),
        )

    return fetch_developments()


def _rank_by_significance(
    developments: list[Development],
) -> list[tuple[Development, SignificanceScore]]:
    """Score every development with free heuristics and rank highest first.

    No API call here — this happens before any model spend, and it's what
    decides which developments are worth paying for an analysis call.
    Developments older than the age cutoff are dropped before scoring;
    a trusted-source bonus alone can otherwise outweigh a fully decayed
    recency bonus and let stale, months-old content back into a brief
    that's meant to track what's new this week.
    """
    recent = filter_by_age(developments)
    scored = [(d, score_development_significance(d)) for d in recent]
    return sort_by_significance_desc(scored)


def _analyze_all(
    scored: list[tuple[Development, SignificanceScore]],
) -> list[tuple[Development, Analysis]]:
    results: list[tuple[Development, Analysis]] = []
    total = len(scored)

    print(f"Analyzing {total} developments...")
    print()

    for index, (development, score) in enumerate(scored, start=1):
        print(f"Analyzing article {index} of {total}...")
        try:
            analysis = analyze_development(development)
        except Exception as exc:
            print(
                f"  Warning: failed to analyze '{development.title}': {exc}",
                file=sys.stderr,
            )
            continue
        analysis.included_because = describe_inclusion(score)
        results.append((development, analysis))

    return results


def _save_outputs(
    analyzed: list[tuple[Development, Analysis]],
    report: str,
    generated_at: datetime,
) -> tuple[Path, Path, Path, Path]:
    REPORTS_DIR.mkdir(exist_ok=True)
    daily_txt, daily_json, archived_txt, archived_json = report_paths(
        PROJECT_ROOT,
        REPORTS_DIR,
        generated_at,
    )

    daily_txt.write_text(report, encoding="utf-8")
    save_brief_json(daily_json, analyzed, generated_at=generated_at)
    archived_txt.write_text(report, encoding="utf-8")
    save_brief_json(archived_json, analyzed, generated_at=generated_at)

    return daily_txt, daily_json, archived_txt, archived_json


def run(use_test_data: bool = False) -> int:
    """Execute the weekly intelligence workflow."""
    try:
        mode = "TEST" if use_test_data else "LIVE"
        ingestion = _ingest(use_test_data)

        if not ingestion.developments:
            print("No developments found. Exiting.")
            return 1

        ranked = _rank_by_significance(ingestion.developments)

        _print_ingestion_summary(
            mode=mode,
            total_queries=ingestion.total_queries,
            articles_fetched=ingestion.articles_fetched,
            unique_after_dedup=ingestion.unique_after_dedup,
            top_developments=[d for d, _ in ranked[:TOP_DISCOVERIES_COUNT]],
        )

        selected = ranked[:MAX_DEVELOPMENTS_TO_ANALYZE]
        if len(selected) < len(ranked):
            print(
                f"Cost control: analyzing {len(selected)} of "
                f"{len(ranked)} developments "
                f"(limit: {MAX_DEVELOPMENTS_TO_ANALYZE} most significant)."
            )
            print()

        analyzed = _analyze_all(selected)
        if not analyzed:
            print("No developments were successfully analyzed. Exiting.", file=sys.stderr)
            return 1

        print("Re-ranking post-potential across the batch...")
        analyzed = rerank_post_potential(analyzed)
        print()

        print("Generating report...")
        generated_at = datetime.now(timezone.utc)
        report = generate_report(analyzed, generated_at=generated_at)

        print("Saving report...")
        daily_txt, daily_json, archived_txt, archived_json = _save_outputs(
            analyzed,
            report,
            generated_at,
        )
        print(f"Saved: {daily_txt}")
        print(f"Saved: {daily_json}")
        print(f"Archived: {archived_txt}")
        print(f"Archived: {archived_json}")

        print()
        print(report)
        return 0

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Assay — a personal payments research assistant."
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Use hardcoded test developments instead of live RSS feeds.",
    )
    sys.exit(run(use_test_data=parser.parse_args().test))


if __name__ == "__main__":
    main()
