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