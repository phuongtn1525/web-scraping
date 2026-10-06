# MotoVN Scraper Progress

## Done ✅
- honda.csv — 15 big bikes, all columns clean

## In Progress ⚠️
- kawasaki — specs OK, price null (JS-rendered)
  - Cần kiểm tra Ctrl+U xem RRP_Numeric có value không
  - Nếu không → cần Selenium

## Not Started ❌
- yamaha, triumph, ducati, aprilia
- harley, royal_enfield, cfmoto, moto_guzzi

## Key fixes done
- extract_numbers() — handles Vietnamese . and , separators
- honda: category=4 filter, cylinders x[yi]-lanh regex
- kawasaki: price from detail page (div.headThree)

## Schema
brand, model_name, category, price_vnd, availability,
displacement_cc, cylinders, horsepower_hp, torque_nm,
weight_kg, seat_height_mm, tank_liter, source_url, scraped_at

## Pipeline infrastructure (2026-07-23)
- Added `utils/canonical.py` (shared year/model-key/price-classification logic used by both
  `normalize_schema.py` and the new reconciliation pipeline).
- Added `allbrands_pdf.py` — unified multi-brand PDF runner (fixes the old per-brand scripts
  clobbering `data/raw/pdf/master_pdf.csv`).
- Added `reconcile.py` — joins crawl + PDF masters into `data/canonical_master.csv` with
  per-field provenance, 3-state price status (`official_listed`/`on_request`/`undetermined`),
  and displacement-based price estimation for unpriced rows.
## Roadmap — PDF cut-over to crawl-only (2026-10-06)

### Pre-task-0 data clean-up (data/raw only)
- Filled 21 null/contact cells in latest snapshot rows of `data/raw/*.csv`; every change is in
  `reports/raw_fills_20261006.csv`. Originals backed up to `data/raw_backup_20261006/`.
- Added `model_year` column to every raw CSV (year from name; `<name>` without year whose
  `<name> 2026` exists → 2023).
- User rules: Royal Enfield spec PDFs linked from the RE website count as crawl (only local PDF
  files are excluded); Ducati promo price on the official Ducati VN page/FB = official price;
  BMW rows with the same model name share data across URL changes; Ducati "Panigale New V2"
  renamed to "Panigale V2 S" in raw.
- Scrapers don't produce these yet → next `allbrands.py` run will reintroduce the nulls / old
  name until task 2–3 move the rules into code.

### Task 0 — snapshot baseline ✅ (2026-10-06)
- `data/archive/canonical_master_pre_pdfcut_20261006.csv` (194 rows),
  `data/archive/master_models_pre_pdfcut_20261006.csv` (181 rows). git tag `pre-pdf-cut`.
- `master_pdf.csv` deliberately NOT archived: user decision to drop all local-PDF data. (It
  lives at `data/raw-pdf/pdf/master_pdf.csv`, not `data/raw/pdf/` as the code expects.)
- `scripts/source_coverage.py` → `reports/coverage_before.csv` (brand × field).
- Baseline: 194 rows, 184 ≥200cc; torque_nm non-null 184, from crawl 171, crawl + VN-market 168.
  13 rows fully from PDF (ducati 7, yamaha 5, royal_enfield 1); 28 rows price `estimated`
  (ducati 19, yamaha 5, harley 2, bmw 1, royal_enfield 1); 3 royal_enfield rows are crawl but
  foreign-market spec (Classic 350 AU, Super Meteor 650 AU, New Himalayan 450 IN).
- Known gaps the coverage file cannot see: kawasaki `FALLBACK_STATIC_SPECS` (W175 tank) is
  labelled `crawl`; canonical has 11 duplicate (brand, model_key).

### Task 1 — crawl gap per brand ✅ (2026-10-06)
- `reports/crawl_gap.csv` (15 rows). Evidence HTML in `logs/<brand>_<model>_raw.html`
  (fetched by `scripts/fetch_samples.py`; not committed).
- Local-PDF rows (13: ducati 7, yamaha 5, RE 1) are all duplicates/old variants of models already
  crawled → just drop, no scraper work.
- Estimated prices (15 on crawl rows) are on_request on the VN page → drop estimates, keep
  on_request. Exception: BMW R 12 nineT shows a pre-order price (689 tr) the scraper misses.
- Scraper gaps for task 2 (`vn_page_has_field = yes`): BMW cylinders written as words
  ("hai xi-lanh", "2 xy-lanh"); BMW weight takes dry instead of wet (F 450 GS, R 12 G/S —
  check all BMW); Kawasaki Z900RS SE weight label "Trọng lượng*"; RE Classic 350 spec-PDF link
  is set by JS; BMW R 12 nineT pre-order price. Unknown: CFMOTO 450SR seat (Wix, JS-rendered).
- Accepted nulls/carry-overs: BMW R 1300 GS 2026 page has no tank row; F 900 XR delisted (404).
- Labelling only: Kawasaki W175 static tank, RE foreign-market specs.
