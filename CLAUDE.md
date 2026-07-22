# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A scraper for the Vietnamese motorcycle market ("MotoVN"). Per-brand scrapers pull model
listings + specs + prices from manufacturer/dealer sites (Honda, Yamaha, Kawasaki, Ducati,
Harley, BMW, etc.), normalize them into a common row schema, and merge everything into a
master CSV for downstream analysis (see `notebooks/explore.ipynb`).

`PROGRESS.md` tracks which brands are done/in-progress/not-started and any brand-specific
gotchas discovered so far (e.g. JS-rendered prices requiring Selenium/Playwright) — check and
update it when you finish work on a brand's scraper.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate       # Windows
pip install -r requirements.txt
```

`requirements.txt` was generated from a partial `pip freeze` and is missing packages the code
actually imports — notably `python-dotenv` (used by `config/settings.py`) and `playwright`
(used by `scrapers/harley_scraper.py` as a fallback for JS-rendered content). Install those
manually if setting up a fresh environment:

```bash
pip install python-dotenv playwright
playwright install chromium
```

Optional overrides go in `config/.env` (gitignored): `USER_AGENT`, `REQUEST_DELAY`.

## Commands

Run everything (all registered scrapers, overwrite-style):
```bash
python main.py
```

Run the alternate full pipeline (append-history style, subset of brands, supports filtering):
```bash
python allbrands.py                       # all brands in allbrands.py's SCRAPERS dict
python allbrands.py --only honda yamaha    # just these brands
python allbrands.py --skip harley          # everything except these
```

Run/debug a single brand (ad-hoc, prints results to stdout):
```bash
python honda.py
python kawasaki.py
# etc. — one thin runner script per brand at repo root
```

Post-process a merged CSV into the normalized/QA'd schema:
```bash
python normalize_schema.py [path-to-master-csv]   # defaults to master_models.csv
# writes canonical_models.csv with year extraction, price-status normalization,
# foreign-market spec flags, and flag_price/flag_torque/flag_range QA columns
```

Inspect a new brand's site to find CSS selectors before writing a scraper for it:
```bash
python utils/selector_finder.py
# interactive: prompts for a brand key from config.settings.BRAND_URLS,
# prints candidate elements/classes, optionally dumps raw HTML to logs/<brand>_raw.html
```

There is no test suite or linter configured in this repo.

## Architecture

### Two separate top-level pipelines — don't assume they're in sync

- **`main.py`**: loops over `ALL_SCRAPERS` (from `scrapers/__init__.py`), calls
  `save_to_csv()` per brand (**overwrites** `data/raw/<brand>.csv` every run), then
  `merge_all_brands()` concatenates all `data/raw/*.csv` into `data/processed/all_motorcycles.csv`.
- **`allbrands.py`**: has its **own** `SCRAPERS` dict (currently missing `cfmoto` and `kove`,
  which do exist in `ALL_SCRAPERS`). Calls `append_history()` per brand (appends and dedups
  same-day rows, so history across days is preserved rather than overwritten), takes the
  `latest_snapshot()` of each, and concatenates into `data/master_models.csv`.

When adding a new brand scraper, register it in **both** `scrapers/__init__.py`
(`ALL_SCRAPERS`) and `allbrands.py`'s `SCRAPERS` dict if it should run in the full pipelines —
these lists are maintained by hand and can drift.

### Scraper layer

- `scrapers/base_scraper.py` — `BaseScraper` (ABC). Subclasses set `brand` and `base_url` class
  attributes and implement `scrape() -> list[dict]`. Provides:
  - `self.get(url)` — session with retry/backoff (429/500/502/503), sleeps `REQUEST_DELAY`
    seconds before every request, raises on HTTP errors.
  - `self.empty_record(source_url)` — returns a dict pre-filled with all `SCHEMA_FIELDS` (from
    `config/settings.py`) set to `None`, plus `brand`, `source_url`, `scraped_at`. Scrapers
    build each row by mutating a copy of this.
- `scrapers/<brand>_scraper.py` — one class per brand. Each typically defines `SPEC_KEYWORDS`
  (Vietnamese label → schema field mapping) and `CATEGORY_KEYWORDS` (URL/name substrings →
  category), then implements `scrape()` to list models and `_scrape_specs()`/similar to pull
  per-model detail-page data. Selectors are brand-specific and brittle since each site has a
  different markup structure — expect to update them when a manufacturer redesigns their site.
- Sites that render price/specs via JS need special handling — see `harley_scraper.py`
  (Playwright fallback) and `kawasaki_scraper.py` (`FALLBACK_SPEC_URLS`/`FALLBACK_STATIC_SPECS`,
  which pull missing specs from Kawasaki's US site and convert units, e.g. gallons → liters).
- `scrapers/hyosung_scraper.py` is a stub (`scrape()` returns `[]`) and is commented out of
  `ALL_SCRAPERS` — `BRAND_URLS` has no `"hyosung"` entry, so instantiating it will `KeyError`.

### Config

- `config/settings.py` — `BRAND_URLS` (brand key → listing page URL), `HEADERS`/`HARLEY_HEADERS`,
  `REQUEST_DELAY`, and `SCHEMA_FIELDS` (the canonical raw-scrape row schema: brand, model_name,
  category, price_vnd, availability, displacement_cc, cylinders, horsepower_hp, torque_nm,
  weight_kg, seat_height_mm, tank_liter, source_url, scraped_at).

### Utils

- `utils/parser.py` — BeautifulSoup helpers: `safe_text`/`safe_attr`, `parse_spec_table` (handles
  table/dl/label-class spec layouts), and `extract_numbers()` which handles Vietnamese numeric
  formatting (`.` as thousands separator, `,` as decimal).
- `utils/exporter.py` — `save_to_csv()` (overwrite, used by `main.py` and single-brand debug
  scripts), `append_history()` (append + drop same-day duplicates on
  `brand`+`model_name`+`scraped_at`, used by `allbrands.py`), `latest_snapshot()` (most recent
  row per brand+model from a history CSV), `merge_all_brands()` (concat all `data/raw/*.csv`).
- `utils/logger.py` — `get_logger(name)` writes to both console and `logs/scraper_<YYYYMMDD>.log`.

### Post-processing schema

`normalize_schema.py` reads a merged CSV and produces `canonical_models.csv` with a richer
schema (`CANONICAL_COLS` in that file) — splits model year out of the name, normalizes price
into `price_vnd`/`price_status` (`official_listed` vs `on_request`), flags specs sourced from
foreign (non-VN) markets, and adds QA flags (`flag_price`, `flag_torque`, `flag_range`) for rows
that look suspicious and warrant manual review. This schema is a superset/reshaping of
`SCHEMA_FIELDS` — the two are not automatically kept in sync when fields change.

### Data layout

- `data/raw/<brand>.csv` — per-brand scrape output (history-appended or overwritten depending on
  which pipeline produced it).
- `data/processed/all_motorcycles.csv` — output of `main.py`'s `merge_all_brands()`.
- `data/master_models.csv` — output of `allbrands.py`.
- `canonical_models.csv` (repo root) — output of `normalize_schema.py`.
- `data/raw/`, `data/processed/`, and `.env` are gitignored; `logs/*.log` currently are not.
