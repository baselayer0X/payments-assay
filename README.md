# Assay

A personal payments research assistant that filters signal from noise and surfaces article ideas for Base Layer — tracking payment infrastructure, stablecoins, agentic commerce, and tokenized deposits.

This is **not** a newsletter generator. It is a research assistant for Base Layer — designed to track what matters, surface second-order implications, and build a queue of article and build ideas.

## Cadence

**Run this weekly, not daily.** The themes this tracks (stablecoin regulation, treasury infrastructure, agentic payments) don't shift meaningfully day to day. Weekly also cuts API spend roughly 7x versus a daily cron with no loss of signal. Recommended: run it manually once a week (e.g. Monday morning) rather than scheduling it — there's no need to be that deeply in the loop.

## Purpose

1. **Track developments** related to Stripe, Adyen, stablecoins, agentic payments, AI commerce, and tokenized deposits.
2. **Build a historical dataset** through structured JSON archives — useful later for testing how forecasts in this brief actually played out (see "Future use" below).
3. **Surface strategic signal:**
   - important developments
   - second-order implications
   - hidden winners and losers
   - future article opportunities
   - future build ideas
4. **Serve as a personal research assistant** for Base Layer writing and project ideation.

## Features

- Targeted Google News RSS ingestion with noise-reduced search queries
- Article normalization with exact RSS URL preservation
- Title-based deduplication
- **Age cutoff** — developments older than 12 days are dropped before scoring, so a trusted-source bonus alone can't pull stale, months-old content into a brief meant to track what's new this week
- **Free significance ranking** — a heuristic scorer (trusted-source bonus, keyword bonus, recency bonus) ranks "top developments discovered" and decides which developments are worth an analysis call, before any API spend
- **Included Because** — one deterministic sentence per development explaining why it made the cut, generated from the heuristic score directly, not by the model
- GPT-powered strategic analysis with theme classification
- **Batch reranker** — a second pass that re-classifies post_potential relative to the rest of that week's batch instead of grading each item alone, backed by a deterministic cap (max 5 build-and-write) in case the model still grades generously
- **Signal strength scoring** (1–10) for strategic importance
- **Article angle generation** for Base Layer thesis ideas
- **Product opportunity surfacing** for B2B infrastructure ideas
- **Falsifiable predictions** for future tracking
- Controlled vocabulary tagging (approved themes)
- Daily market summary with dominant themes, average signal strength, and highest-signal development
- Plain-text intelligence brief grouped by post potential
- Cost control: analyzes up to 15 most recent developments per run
- Structured JSON persistence for historical analytics
- Human-readable dated filenames (`daily_brief_June_28_2026.txt`) and timestamped archives in `reports/`
- Smoke testing via `python main.py --test`

## Installation

1. **Navigate to the project:**

   ```bash
   cd payments-assay
   ```

2. **Create a virtual environment:**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

4. **Configure your API key:**

   ```bash
   cp .env.example .env
   ```

   Edit `.env` and add your key.

## Usage

**Live mode (RSS feeds) — run this once a week:**

```bash
python main.py
```

**Test mode (3 hardcoded developments, no RSS network calls):**

```bash
python main.py --test
```

### Workflow

1. Fetch RSS articles from targeted search queries
2. Deduplicate by title
3. Drop anything older than 12 days
4. Score every remaining development with free heuristics (trusted source / keywords / recency) — no API call
5. Rank by significance and select the top 15
6. Analyze each selected development with GPT
7. Re-rank post_potential relative to the whole batch (the reranker pass)
8. Generate a plain-text report with daily market summary
9. Save `daily_brief_<Month>_<DD>_<YYYY>.txt` and matching JSON
10. Archive to `reports/brief_<Month>_<DD>_<YYYY>_<HHMMSS>.{txt,json}`

### Observability

Each run prints an ingestion summary:

```
==================================================
RSS INGESTION SUMMARY
==================================================

Mode: LIVE
Total search queries: 11
RSS articles fetched: 42
Unique developments after deduplication: 28

Top developments discovered:

1. ...
2. ...
3. ...

==================================================
```

Analysis progress is logged per article:

```
Analyzing 15 developments...

Analyzing article 1 of 15...
```

## Architecture

```
payments-assay/
├── main.py              # Workflow orchestration, logging, cost control
├── sources.py           # Google News RSS ingestion, dedup, free significance scoring
├── analyzer.py          # GPT analysis, theme validation, URL stripping
├── report_generator.py  # Plain-text brief and daily market summary
├── serialization.py     # JSON export/import for historical dataset
├── models.py            # Dataclasses, theme vocabulary, constants
├── requirements.txt
├── README.md
├── .env.example
├── daily_brief_<date>.txt   # Latest plain-text brief for the run date
├── daily_brief_<date>.json  # Latest structured brief with themes
└── reports/                 # Archived text and JSON briefs
```

### Pipeline diagram

```mermaid
flowchart TD
    A["Google News RSS<br/>11 search queries"] --> B["sources.py<br/>fetch · normalize · dedupe by title"]
    B --> C0["sources.py<br/>filter_by_age()<br/>drop anything older than 12 days"]
    C0 --> C["sources.py<br/>score_development_significance()<br/>free heuristic: trusted source + keywords + recency"]
    C --> D["main.py<br/>rank by significance, select top 15<br/>(cost control)"]
    D --> E["analyzer.py<br/>GPT analysis: summary, second-order,<br/>winners/losers, prediction, themes"]
    E --> R["analyzer.py<br/>rerank_post_potential()<br/>re-grades post_potential against the whole batch<br/>+ deterministic cap: max 5 build-and-write"]
    R --> F["report_generator.py<br/>plain-text brief<br/>grouped: build-and-write / maybe / skip"]
    R --> G["serialization.py<br/>JSON archive"]
    F --> H["daily_brief_DATE.txt"]
    G --> I["daily_brief_DATE.json<br/>+ reports/ timestamped archive"]
```

The split that matters: everything left of **D** costs nothing — no model call, just heuristics. Only what survives that free filter reaches the GPT call in **E**. And **E** itself is the same trap an embedding-only RAG search falls into: it scores each item alone, with no view of the other 14. **R** is the reranker — the one place anything gets graded against the rest of the field instead of in a vacuum, exactly the role a reranker plays after a vector search returns its shortlist.

### Data flow

```
RSS feeds → Development → Significance Score → GPT Analysis → Report + JSON archive
                              ↓ (free, no API call)      ↓              ↓
                       ranks + selects top 15      exact URL preserved   themes validated
                                                                        against vocabulary
```

### RSS search terms

Queries are intentionally specific to reduce noise. Generic terms like "Visa" or "Circle" are excluded.

- Stripe Payments, Stripe Agentic commerce
- Adyen Agentic, Adyen stablecoins
- Circle USDC
- Visa stablecoin, Visa B2B stablecoin
- stablecoins payments, tokenized deposits
- agentic payments, AI agents payments

### Report structure

The brief opens with a **Daily Market Summary** (top themes by frequency), followed by three sections:

1. **BUILD AND WRITE** — major strategic shifts with strong Base Layer article potential
2. **MAYBE** — interesting but needs more evidence
3. **SKIP** — commodity news

Each development includes title, source, published date, analysis, signal strength, themes, article angle, product opportunity, prediction, winners/losers, forecast horizon, second-order implications, post potential, and the original RSS URL.

JSON archives persist all analysis fields for future analytics. Older JSON without newer fields loads with safe defaults.

### Historical dataset

Every run saves structured JSON with full development and analysis payloads, including themes.

```python
from pathlib import Path
from serialization import load_brief_json

items, generated_at = load_brief_json(Path("reports/brief_2026-06-27_120000.json"))
```

This dataset exists for one concrete future use: every analysis includes a dated, falsifiable prediction. Once enough time has passed (think 12–24 months out), this archive becomes a real benchmark set for testing whether the model's forecasts and confidence were actually calibrated — the same question at the core of the eval-harness project. Nothing more is planned on top of this dataset until that point. No dashboard, no email digest, no analytics layer — those would be solving a problem that doesn't exist yet.

## License

Personal use. Adapt as needed for your intelligence workflow.
