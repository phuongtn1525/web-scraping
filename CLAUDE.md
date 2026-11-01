# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A scraper for the Vietnamese motorcycle market ("MotoVN"). Per-brand scrapers pull model
listings + specs + prices from manufacturer/dealer sites (Honda, Yamaha, Kawasaki, Ducati,
Harley, BMW, etc.), normalize them into a common row schema, and merge everything into a
master CSV for downstream analysis (see `notebooks/explore.ipynb`), then upload to Supabase.

**Current direction (Oct 2026): crawl-only canonical dataset.** Locally downloaded PDF files
are being cut out of the canonical data to protect data integrity. Every value in the canonical
dataset must come from a web crawl — VN-market pages first, then labelled fallback crawls (see
integrity rules). The local-PDF pipeline (`allbrands_pdf.py`, `*pdf.py`, `scrapers_pdf/`) was
deleted on 2026-10-06 (recoverable from git tag `pre-pdf-cut`); don't recreate it. See
"Roadmap" at the bottom for the migration plan.

`PROGRESS.md` tracks which brands are done/in-progress/not-started and any brand-specific
gotchas discovered so far (e.g. JS-rendered prices requiring Selenium/Playwright) — check and
update it when you finish work on a brand's scraper or a roadmap task.

## Data integrity rules (non-negotiable)

These override convenience. If code violates one, flag it before changing anything else.

- **Null over fabrication.** Never estimate, impute, or infer a value. Missing is better than
  wrong, especially for price. No regression/analogy price estimates in the canonical data.
- **Web crawl only — no local PDF files.** Canonical values come from pages fetched during the
  crawl. Allowed, in priority order: VN-market page (`oem_vn`/`dealer_vn`) → brand-site PDF
  fetched from the web, e.g. Royal Enfield, whose site publishes specs only as PDF
  (`oem_web_pdf`) → fallback crawl of a foreign official page when the VN page lacks the field,
  e.g. Kawasaki US (`oem_foreign`). Values from locally downloaded PDFs (`scrapers_pdf/`,
  `allbrands_pdf.py`, `data/raw-pdf/`) are never allowed. Every non-VN value must carry its
  source label and URL. The only hardcoded value allowed is Kawasaki `FALLBACK_STATIC_SPECS`
  (W175 tank 12.1 L, converted from the US page), labelled `static_fallback`; add no others.
- Royal Enfield Vietnam uses the same spec as other markets, so RE AU/IN/global spec values are
  valid for VN.
- Ducati: the "giá ưu đãi" published by Ducati Vietnam (site or official Facebook) is the
  official price for this brand. Since 2026-10 the Ducati Vietnam site is
  ducatiasiapacific.com/vietnam (ducativietnam.com redirects there); its "Retail Price (VND)" is
  the listed price. Its pages give few specs: the rest comes from the ducati.com page the VN page
  links (`oem_foreign`). Model years come from the user's register (see PROGRESS.md 2026-10-30).
- **Pricing standard:** `price_vnd` = giá niêm yết, đã VAT, chưa phí lăn bánh, trước khuyến mãi.
  A published pre-order / launch price ("giá nhận đặt sớm từ …", e.g. BMW R 12 nineT) counts as
  the official price.
- `on_request` is a valid official price status, not missing data.
- Kawasaki: `kawasaki-motors.vn` for specs **and** price (decided 2026-10-10: MaxMoto lists only
  ~12 Kawasaki models and its regular prices matched the OEM ones). MaxMoto is a cross-check
  only — the scraper warns on mismatch and never overwrites the OEM price.
- Odd prices (not rounded to thousands) are kept and flagged `price_is_odd`, never nulled.
- `weight_type` and `weight_kg` always come from the same source page; wet weight overwrites dry
  weight when both are present on that page. When the page gives a plain weight with no wet/dry
  label, `weight_type` = `unspecified`.
- Only brands officially launched in Vietnam (sold by the brand or its official distributor /
  dealers). Kove was removed on 2026-10-10: its only VN source was a private importer
  (hypmoto.com).
- Third-party spec sites (e.g. 1000ps.com) are not allowed, even as fallback — use the brand's
  own foreign official page (`oem_foreign`) or leave null.
- `needs_review` means "auto-flagged, a human should check" — it does NOT exclude the row from
  analysis.
- Analysis scope is ≥200cc via `is_big_displacement`; small-displacement bikes stay in the DB
  but are excluded from `v_models_analysis`.
- Segment taxonomy: `segment_detail` (11 values, kept for RAG) + `segment_main` (5 groups, for
  statistics).

## Scraper patterns

- Vietnamese numbers: `.` = thousands separator, `,` = decimal separator (`utils/parser.py`
  `extract_numbers()`).
- Honda publishes power in kW → convert to HP (×1.341), only when the value is ≤200.
- Iterate over model **containers** and read price/specs inside each container. Never pair
  prices to models by list index — it causes cross-model price misalignment.
- Emit a warning when two models of clearly different displacement in the same brand share an
  identical price.
- Per-brand workflow: inspect HTML → implement/adjust scraper → run test → upload CSV for
  review → fix → re-check → next brand. Don't finalize a selector fix without the actual HTML
  fragment.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate       # Windows
pip install -r requirements.txt
```

`requirements.txt` is pinned to the versions in `.venv` (UTF-8; includes `python-dotenv` for
`config/settings.py` and `playwright` for the Harley JS fallback). Playwright also needs its
browser once:

```bash
playwright install chromium
```

Optional overrides go in `config/.env` (gitignored): `USER_AGENT`, `REQUEST_DELAY`.

## Commands

Full crawl pipeline (append-history, the one to use for the canonical dataset):
```bash
python allbrands.py                       # all brands in scrapers.SCRAPERS
python allbrands.py --only honda yamaha    # just these brands
python allbrands.py --skip harley          # everything except these
```
Caution: `--only`/`--skip` rewrite `data/master_models.csv` with **only the brands crawled in
that run** (history in `data/raw/` is kept). Re-run without filters before `build_canonical.py`.

`legacy/main.py` is the old overwrite-style pipeline (overwrites `data/raw/<brand>.csv` history)
— do not run it.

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

Build the crawl-only canonical dataset (run after `allbrands.py`):
```bash
python build_canonical.py [master_csv] [out_csv]   # defaults: data/master_models.csv → data/canonical_master.csv
```
Refuses to write (exit 1) if any value has a source outside the allowed page types, a value
lacks its `<field>_url`, weight/type are unpaired, or (brand, model_key) is duplicated.
`legacy/reconcile.py` is the old crawl+PDF reconcile — do not run or extend it.

Product images (one official image per model, replaces the 3D viewer; run after
`build_canonical.py`, then rebuild so the images are merged):
```bash
python crawl_images.py                    # all brands → data/images.csv
python crawl_images.py --only honda bmw   # these brands; other rows kept
python build_canonical.py                 # merges image_url + image_source_url
```
Per-site rules live in `utils/images.py`; a brand without a rule uses og:image, which must be
checked by eye first (on several sites it is a logo or one picture for every model).

QA gate — must PASS (exit 0) before any export (e.g. Supabase):
```bash
python validate.py [canonical_csv] [report_csv]   # defaults: data/canonical_master.csv → reports/qa_report.csv
```
Errors (fail): source outside allowed types, oem_foreign/static_fallback without URL,
`price_vnd_estimate` column, weight without type / type from another source, ≥200cc without
displacement or inconsistent `is_big_displacement`, duplicate (brand, model_key), invalid
`model_status`. Warnings only:
same price for different displacement within a brand, `price_is_odd`.

Prepare Supabase import files (this project never uploads; the user imports by hand):
```bash
python export_supabase.py [canonical_csv] [out_dir]   # defaults: data/canonical_master.csv → export/supabase/
```
Runs `validate.py` first and writes nothing unless it passes. Output: `schema.sql`
(models / price_snapshots / field_sources + view `v_models_analysis`), the three CSVs, `seed.sql`,
`verify.sql` and `manifest.csv` (expected row counts). Snapshots use the same history masking as
`build_canonical.py`. Import steps: `export/supabase/README.md`.

Source coverage of a canonical CSV (brand × field, by `<field>_source`):
```bash
python scripts/source_coverage.py [canonical_csv] [out_csv]   # defaults: archive → reports/coverage_before.csv
```
Task 6 (after): `python scripts/source_coverage.py data/canonical_master.csv reports/coverage_after.csv`
then `python scripts/coverage_diff.py` → `reports/coverage_diff.csv`. Lineage write-up:
`docs/data_lineage.md` (update it when sources or coverage change).

Inspect a new brand's site to find CSS selectors before writing a scraper for it:
```bash
python utils/selector_finder.py
# interactive: prompts for a brand key from config.settings.BRAND_URLS,
# prints candidate elements/classes, optionally dumps raw HTML to logs/<brand>_raw.html
```

There is no test suite or linter configured in this repo; `validate.py` is the data QA gate.

## Architecture

### Pipeline and scraper registry

Pipeline: `allbrands.py` → `build_canonical.py` → `validate.py`.

- **`scrapers/__init__.py` `SCRAPERS`** is the single registry (brand key → scraper class). The
  key is also the history file name `data/raw/<key>.csv`. Register new brands there only.
  `ALL_SCRAPERS` is a derived list kept for `legacy/main.py`.
- **`allbrands.py`** imports `SCRAPERS`, calls `append_history()` per brand (appends and dedups
  same-day rows, so history across days is preserved), takes the `latest_snapshot()` of each,
  and concatenates into `data/master_models.csv`.
- Add each new brand's site host to `HOST_PAGE_TYPES` in `build_canonical.py` (oem_vn/dealer_vn).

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
  per-model detail-page data. Selectors are brand-specific and brittle — expect to update them
  when a manufacturer redesigns their site.
- JS-rendered sites: `harley_scraper.py` uses a Playwright fallback (allowed — still a VN page).
- `kawasaki_scraper.py` has `FALLBACK_SPEC_URLS`/`FALLBACK_STATIC_SPECS` that pull missing specs
  from Kawasaki's **US** site and convert units. Allowed (fallback crawl + the one permitted
  static value), but the rows must be labelled `oem_foreign`/`static_fallback` — today they
  are indistinguishable from `crawl` (fixed in Roadmap task 2).
- `scrapers/hyosung_scraper.py` is a stub (`scrape()` returns `[]`) and is commented out of
  `SCRAPERS` — `BRAND_URLS` has no `"hyosung"` entry, so instantiating it will `KeyError`.

### Config

- `config/settings.py` — `BRAND_URLS` (brand key → listing page URL), `HEADERS`/`HARLEY_HEADERS`,
  `REQUEST_DELAY`, and `SCHEMA_FIELDS` (the canonical raw-scrape row schema: brand, model_name,
  category, price_vnd, availability, displacement_cc, cylinders, horsepower_hp, torque_nm,
  weight_kg, seat_height_mm, tank_liter, source_url, scraped_at).

### Utils

- `utils/parser.py` — BeautifulSoup helpers: `safe_text`/`safe_attr`, `parse_spec_table` (handles
  table/dl/label-class spec layouts), and `extract_numbers()` (Vietnamese number format).
- `utils/exporter.py` — `save_to_csv()` (overwrite), `append_history()` (append + drop same-day
  duplicates on `brand`+`model_name`+`scraped_at`), `latest_snapshot()` (most recent row per
  brand+model from a history CSV), `merge_all_brands()` (concat all `data/raw/*.csv`).
- `utils/logger.py` — `get_logger(name)` writes to both console and `logs/scraper_<YYYYMMDD>.log`.
- `utils/canonical.py` — shared canonicalization helpers: `extract_year`, `model_key`, 2-state
  `norm_price` (kept only so `normalize_schema.py` output never changes), 3-state
  `classify_price_tristate`, `foreign_market_flags`, and `flag_price`/`flag_torque`/`flag_range`.

### Post-processing schema

`normalize_schema.py` reads a merged CSV and produces `canonical_models.csv` (`CANONICAL_COLS`)
— splits model year out of the name, normalizes price into `price_vnd`/`price_status`
(`official_listed` vs `on_request`), flags foreign-market specs, and adds QA flags. This schema
is a superset/reshaping of `SCHEMA_FIELDS` — the two are not automatically kept in sync.

### Canonical layer (`build_canonical.py`)

Crawl-only: reads `data/master_models.csv` (+ crawl history `data/raw/*.csv` for backfill),
writes `data/canonical_master.csv`. `<field>_source`
holds the source **page type** — one of `oem_vn`, `dealer_vn`, `oem_web_pdf`, `oem_foreign`,
`static_fallback` — plus `<field>_url`. Scraper-set labels win; unlabelled values take the page
type of the row's own `source_url` via `HOST_PAGE_TYPES` (add a host there when adding a brand,
or the build fails). 3-state price status, no estimate columns, no PDF data.
- `model_family_key` = name without year; `model_key` = family key + `_<model_year>` when the
  year is known (unique per brand). Name without year with a `<name> 2026` twin → year 2023.
- `segment_detail` = scraper category (+ `SEGMENT_OVERRIDES` for `other`); `segment_main` via
  `SEGMENT_MAIN` (naked / sport / adventure_offroad / cruiser_touring / retro_classic).
- `weight_kg` is one universal weight field; `weight_type` is informational (`unspecified` when
  the page gives a plain weight).
- `model_status`: `discontinued` = model taken down from the brand's listing (absent from the
  brand's latest crawl, row kept from an older snapshot), else `continued`. Not a review reason.
- **History backfill** (user rule 2026-10-10: full known data beats gaps): a field the latest
  crawl left empty / `contact` is filled from the most recent older crawl of the same
  (brand, model_name) that had it, keeping that row's page type + URL; `backfilled_fields`
  records `field@date`. Never donors: values from scraper code removed in task 2
  (`UNTRUSTED_BEFORE_FIX`), and manual clean-up cells that only copied an earlier crawl
  (`reports/raw_fills_20261006.csv`). Ducati VN Facebook prices (URL kept) are valid donors.
- `needs_review` + `review_reasons`: flag_price/flag_torque/flag_range, price undetermined,
  weight_type unknown, no segment.

### Data layout

- `data/raw/<brand>.csv` — per-brand scrape output.
- `legacy/` — retired code (`main.py`, `reconcile.py`) and `legacy/data/processed/` (gitignored).
- `data/master_models.csv` — output of `allbrands.py`.
- `canonical_models.csv` (repo root) — output of `normalize_schema.py`.
- `data/raw-pdf/` — downloaded PDFs + old `pdf/master_pdf.csv` from the deleted PDF pipeline.
  Never read into canonical data.
- `data/canonical_master.csv` — canonical dataset, output of `build_canonical.py`.
- `data/archive/` — frozen pre-migration snapshots (Roadmap task 0). Never modify.
- `reports/` — coverage, cross-check, and QA reports produced by the roadmap scripts.
- `data/raw/`, `legacy/data/`, `logs/*.log` and `.env` are gitignored.

## Roadmap — PDF cut-over to crawl-only (Oct 2026)

Do tasks in order; each depends on the previous one's output. Mark progress in `PROGRESS.md`.
Stop and report back after each task with the numbers it produced — do not chain tasks
without review.

### 0. snapshot baseline before pdf cut
Tạo `data/archive/` và copy nguyên `data/canonical_master.csv`, `data/master_models.csv`, `data/raw/pdf/master_pdf.csv` sang `data/archive/` với hậu tố `_pre_pdfcut_20261006`; commit git và tag `pre-pdf-cut`. Viết `scripts/source_coverage.py` đọc file archive, tính theo từng brand và từng field (`price_vnd`, `displacement_cc`, `cylinders`, `horsepower_hp`, `torque_nm`, `weight_kg`, `weight_type`, `seat_height_mm`, `tank_liter`): tổng số dòng, % non-null, % theo từng giá trị `<field>_source` (`crawl`/`pdf`/`foreign_fallback`/`estimated`), xuất `reports/coverage_before.csv`; in riêng số dòng ≥200cc và số dòng có `torque_nm` non-null từ crawl vì đây là predictor chính (r=0.83). Không sửa logic nào ở task này.

### 1. measure crawl gap per brand
Từ `reports/coverage_before.csv`, lập `reports/crawl_gap.csv`: mỗi dòng là (brand, field) có giá trị đến từ `pdf` (file local)/`estimated` — giá trị fallback crawl và PDF trên web hãng không tính là gap, chỉ cần gắn nhãn nguồn — kèm số model bị ảnh hưởng và cột `vn_page_has_field` (yes/no/unknown). Với từng brand có gap, mở trang VN chi tiết của 2 model mẫu bằng `utils/selector_finder.py`, dump HTML vào `logs/<brand>_raw.html` và ghi kết luận vào cột đó. Brand nào trang VN thật sự không công bố field thì chấp nhận null; brand nào có nhưng scraper bỏ sót thì đưa vào task 2.

### 2. purge non-crawl values from scrapers
Giữ `FALLBACK_SPEC_URLS` và `FALLBACK_STATIC_SPECS` trong `kawasaki_scraper.py` nhưng ghi nguồn cho từng field (`oem_foreign`/`static_fallback` + URL) thay vì để lẫn với crawl VN; kiểm tra Kawasaki lấy giá từ MaxMoto, spec từ kawasaki-motors.vn. Grep toàn repo tìm mọi hardcoded spec, URL nước ngoài, hoặc giá trị gán cứng trong scraper: fallback crawl thì giữ và gắn nhãn, giá trị gán cứng khác W175 thì xóa, mọi chỗ đọc PDF từ file local thì xóa. Với các brand `vn_page_has_field = yes` ở `reports/crawl_gap.csv`, bổ sung `SPEC_KEYWORDS`/selector theo workflow từng brand (inspect HTML → sửa → chạy `python <brand>.py` → gửi CSV review). Đảm bảo duyệt theo container, có warning giá trùng khác phân khối, Honda kW→HP ×1.341 khi ≤200. Chạy lại `python allbrands.py` để ra `data/master_models.csv` mới.

### 3. build crawl-only canonical and quarantine pdf
Viết `build_canonical.py` thay `reconcile.py`: chỉ đọc `data/master_models.csv`, giữ 3-state price (`official_listed`/`on_request`/`undetermined`), cờ `price_is_odd`, `needs_review`, `is_big_displacement`, `segment_detail`/`segment_main`, cặp `weight_type`/`weight_kg` cùng nguồn; `<field>_source` chỉ nhận `oem_vn`/`dealer_vn`/`oem_web_pdf`/`oem_foreign`/`static_fallback` kèm `<field>_url`; bỏ hẳn `price_vnd_estimate`, `price_estimate_basis` và mọi giá trị `pdf` (file local)/`estimated`. Ghi đè `data/canonical_master.csv`. Chuyển `reconcile.py` vào `legacy/`. (Bỏ `crosscheck_pdf.py` — không còn dùng PDF local, kể cả để đối chiếu.)

### 4. consolidate pipeline entry points
Tạo một registry duy nhất trong `scrapers/__init__.py` (gồm cả `cfmoto`, `kove`), để `allbrands.py` import từ đó thay cho dict riêng; chuyển `main.py` và `data/processed/` sang `legacy/`. Bổ sung `python-dotenv`, `playwright` vào `requirements.txt` và pin version theo `.venv` hiện tại. Thêm `logs/*.log` vào `.gitignore`.

### 5. add qa gate before export
Viết `validate.py` đọc `data/canonical_master.csv` và fail (exit code ≠ 0) nếu: có `<field>_source` ngoài tập cho phép (`oem_vn`/`dealer_vn`/`oem_web_pdf`/`oem_foreign`/`static_fallback`); giá trị `oem_foreign`/`static_fallback` thiếu `<field>_url`; có cột `price_vnd_estimate`; `weight_kg` non-null mà `weight_type` null hoặc khác nguồn; dòng ≥200cc thiếu `displacement_cc`; trùng (brand, model_key). Chỉ cảnh báo (không fail) cho: giá trùng khác phân khối trong cùng brand, `price_is_odd`. Xuất `reports/qa_report.csv`. Từ đây pipeline chuẩn là `allbrands.py` → `build_canonical.py` → `validate.py`.

### 6. compare coverage and document lineage
Chạy lại `scripts/source_coverage.py` trên dữ liệu mới, xuất `reports/coverage_after.csv` và `reports/coverage_diff.csv` (before/after theo brand × field), in riêng số dòng ≥200cc có `torque_nm` để biết n còn lại cho price–torque correlation và K-Means. Viết `docs/data_lineage.md` (tiếng Anh, dùng cho báo cáo): lý do cắt PDF local, nguồn được phép (gồm PDF trên web hãng và fallback crawl), bảng coverage before/after, lý do time series chỉ có Jun–Jul 2026.

### 7. export to supabase
Chỉ làm sau khi `validate.py` pass. Viết `export_supabase.py` đẩy `data/canonical_master.csv` lên Supabase theo schema khớp ERD (bảng models, prices theo snapshot, source/lineage), tạo lại view `v_models_analysis` lọc `is_big_displacement`. Không upload bảng PDF. Sau khi upload, xác nhận số dòng trên Supabase khớp với CSV.