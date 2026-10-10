"""Crawl brands WITHOUT touching data/raw history: writes reports/task2_review/<brand>.csv
for review (Roadmap task 2 workflow: inspect -> fix -> run -> review CSV).

Usage: python scripts/dry_run.py kawasaki bmw ...
"""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from allbrands import SCRAPERS  # noqa: E402

OUT = "reports/task2_review"
SHOW = ["model_name", "price_vnd", "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
        "weight_kg", "weight_type", "seat_height_mm", "tank_liter"]


def main(brands: list[str]) -> None:
    os.makedirs(OUT, exist_ok=True)
    for brand in brands:
        scraper = SCRAPERS[brand]()
        data = scraper.scrape()
        scraper.default_weight_type(data)
        scraper.warn_same_price(data, brand)
        df = pd.DataFrame(data)
        df.to_csv(f"{OUT}/{brand}.csv", index=False, encoding="utf-8-sig")
        labels = [c for c in df.columns if c.endswith("_source") and c.replace("_source", "") in SHOW + ["price_vnd"]]
        print(f"\n===== {brand}: {len(df)} models -> {OUT}/{brand}.csv | labelled cols: {labels}")
        with pd.option_context("display.width", 250, "display.max_rows", 200, "display.max_columns", 20):
            print(df[[c for c in SHOW if c in df.columns]].to_string(index=False))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
