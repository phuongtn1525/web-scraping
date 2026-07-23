import argparse
import traceback
from pathlib import Path

import pandas as pd

from scrapers_pdf import ALL_SCRAPERS
from scrapers_pdf.base_pdf_scraper import CANONICAL_FIELDS

RAW_DIR = Path("data/raw/pdf")
MASTER_PDF = RAW_DIR / "master_pdf.csv"


def pdf_scrape_one(brand: str, scraper_cls) -> pd.DataFrame:
    scraper = scraper_cls()
    files = scraper.discover()
    print(f"  [{brand}] tìm thấy {len(files)} file PDF")
    data = scraper.scrape()
    df = pd.DataFrame(data).reindex(columns=CANONICAL_FIELDS)
    df.to_csv(RAW_DIR / f"{brand}.csv", index=False, encoding="utf-8-sig")
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="chỉ chạy các hãng này")
    ap.add_argument("--skip", nargs="*", default=[], help="bỏ qua các hãng này")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    scrapers = {cls.brand: cls for cls in ALL_SCRAPERS}
    brands = [b for b in scrapers if (not args.only or b in args.only) and b not in args.skip]

    frames, summary = [], []
    print(f"=== PDF crawl: {len(brands)} hãng ===")
    for brand in brands:
        try:
            df = pdf_scrape_one(brand, scrapers[brand])
            frames.append(df)
            summary.append((brand, len(df), "OK"))
            for _, r in df.iterrows():
                got = sum(pd.notna(r[c]) for c in
                          ["displacement_cc", "horsepower_hp", "torque_nm",
                           "weight_kg", "seat_height_mm", "tank_liter"])
                print(f"      {str(r.model_name)[:42]:42s} | {got}/6 field")
        except Exception as e:
            print(f"  [{brand}] LỖI: {e}")
            traceback.print_exc()
            summary.append((brand, 0, f"FAIL: {e}"))

    if not frames:
        print("Không thu được dữ liệu PDF nào.")
        return

    master = pd.concat(frames, ignore_index=True, sort=False)
    master.to_csv(MASTER_PDF, index=False, encoding="utf-8-sig")

    print("\n=== TỔNG KẾT PDF ===")
    for b, n, st in summary:
        print(f"  {b:14s} | {n:3d} model | {st}")
    print(f"\nMaster PDF CSV: {MASTER_PDF} | {len(master)} dòng | {master['brand'].nunique()} hãng")


if __name__ == "__main__":
    main()
