# web-scraping — data pipeline for Elarus (MotoVN)

Crawler and data-quality pipeline behind [ai-motorcycle-platform](https://github.com/phuongtn1525/ai-motorcycle-platform).
It collects listed prices and specifications of big-displacement motorcycles sold in Vietnam
from 15 brands' official distributor and dealer websites, and turns them into one validated
canonical dataset.

## Pipeline

```
scrapers/<brand>_scraper.py  ->  data/raw/<brand>.csv        append-only crawl history
allbrands.py                 ->  data/master_models.csv      latest snapshot per model
build_canonical.py           ->  data/canonical_master.csv   source labels, 3-state price, flags
validate.py                  ->  reports/qa_report.csv       QA gate, exits 1 on any error
export_supabase.py           ->  export/supabase/            schema, CSVs, seed and verify SQL
```

Every value carries its source page type and URL. Prices are never estimated: a missing
price stays null, and "price on request" is kept as its own state. Where each value comes
from is documented in [docs/data_lineage.md](docs/data_lineage.md).

## Run

```bash
python -m venv venv && venv\Scripts\activate      # Windows
pip install -r requirements.txt
playwright install chromium

python allbrands.py                # all brands; --only ducati bmw / --skip honda
python build_canonical.py
python validate.py                 # must exit 0 before exporting
python export_supabase.py
```

`export_supabase.py` only writes import files; the upload to Supabase is done by hand.
