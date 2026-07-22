import argparse
import traceback
from pathlib import Path

import pandas as pd

from scrapers_pdf.base_pdf_scraper import CANONICAL_FIELDS
from scrapers_pdf.royalenfield_pdf_scraper import RoyalEnfieldPdfScraper

PDF_SCRAPERS = {
    "royalenfield":         RoyalEnfieldPdfScraper,
}

RAW_DIR = Path("data/raw/pdf")
MASTER_PDF = RAW_DIR / "master_pdf.csv"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="chỉ chạy các hãng này")
    ap.add_argument("--skip", nargs="*", default=[], help="bỏ qua các hãng này")
    ap.add_argument("--merge", help="master crawl web để gộp chung")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    brands = [b for b in PDF_SCRAPERS
              if (not args.only or b in args.only) and b not in args.skip]

    frames, summary = [], []
    print(f"=== PDF crawl: {len(brands)} hãng ===")
    for brand in brands:
        try:
            scraper = PDF_SCRAPERS[brand]()
            files = scraper.discover()
            print(f"  [{brand}] tìm thấy {len(files)} file PDF")
            data = scraper.scrape()
            if not data:
                summary.append((brand, 0, "không có dữ liệu")); continue

            df = pd.DataFrame(data).reindex(columns=CANONICAL_FIELDS)
            df.to_csv(RAW_DIR / f"{brand}.csv", index=False, encoding="utf-8-sig")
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
        print("Không thu được dữ liệu PDF nào."); return

    master = pd.concat(frames, ignore_index=True)
    master.to_csv(MASTER_PDF, index=False, encoding="utf-8-sig")

    print("\n=== TỔNG KẾT PDF ===")
    for b, n, st in summary:
        print(f"  {b:14s} | {n:3d} model | {st}")
    print(f"  -> {MASTER_PDF} ({len(master)} dòng)")

    if args.merge:
        web = pd.read_csv(args.merge)
        if "source" not in web:
            web["source"] = "crawl"
        allrows = pd.concat([web, master], ignore_index=True, sort=False)
        allrows.to_csv("master_all.csv", index=False, encoding="utf-8-sig")
        print("\n=== GỘP VỚI CRAWL WEB ===")
        print(f"  web: {len(web)} | pdf: {len(master)} | tổng: {len(allrows)}")
        print(allrows.groupby("source").size().to_string())
        print("  -> master_all.csv")


if __name__ == "__main__":
    main()
