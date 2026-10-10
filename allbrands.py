import argparse
import traceback
from datetime import datetime

import pandas as pd

from utils.exporter import append_history, latest_snapshot

from scrapers.yamaha_scraper import YamahaScraper
from scrapers.honda_scraper import HondaScraper
from scrapers.kawasaki_scraper import KawasakiScraper
from scrapers.bmw_scraper import BMWScraper
from scrapers.ducati_scraper import DucatiScraper
from scrapers.harley_scraper import HarleyScraper
from scrapers.brixton_scraper import BrixtonScraper
from scrapers.benda_scraper import BendaScraper
from scrapers.aprilia_scraper import ApriliaScraper
from scrapers.motoguzzi_scraper import MotoGuzziScraper
from scrapers.voge_scraper import VOGEScraper
from scrapers.qjmotor_scraper import QJMotorScraper
from scrapers.triumph_scraper import TriumphScraper
from scrapers.royalenfield_scraper import RoyalEnfieldScraper
from scrapers.cfmoto_scraper import CFMotoScraper

SCRAPERS = {
    "yamaha":   YamahaScraper,
    "honda":    HondaScraper,
    "kawasaki": KawasakiScraper,
    "bmw":      BMWScraper,
    "ducati":   DucatiScraper,
    "harley":   HarleyScraper,
    "brixton":  BrixtonScraper,
    "benda":    BendaScraper,
    "aprilia":      ApriliaScraper,
    "motoguzzi":    MotoGuzziScraper,   # same history file as motoguzzi.py
    "voge":         VOGEScraper,
    "qjmotor":      QJMotorScraper,
    "triumph":      TriumphScraper,
    "royalenfield": RoyalEnfieldScraper, # same history file as royalenfield.py
    "cfmoto":       CFMotoScraper,
}

MASTER_CSV = "data/master_models.csv"


def _to_dataframe(snapshot) -> pd.DataFrame:
    if isinstance(snapshot, pd.DataFrame):
        return snapshot.copy()
    if isinstance(snapshot, str):
        return pd.read_csv(snapshot)
    if isinstance(snapshot, (list, tuple)):
        return pd.DataFrame(list(snapshot))
    raise TypeError(f"Kiểu snapshot không hỗ trợ: {type(snapshot)}")


def crawl_one(brand: str, scraper_cls) -> pd.DataFrame:
    """Crawl 1 hãng -> append_history -> trả về snapshot dạng DataFrame."""
    scraper = scraper_cls()
    data = scraper.scrape()
    print(f"  [{brand}] crawled: {len(data)} models")
    scraper.default_weight_type(data)
    scraper.warn_same_price(data, brand)

    path = append_history(data, brand)         
    snap = _to_dataframe(latest_snapshot(path)) 

    snap["brand"] = snap.get("brand", brand)
    if "source" not in snap.columns:
        snap["source"] = "crawl"
    if "scraped_at" not in snap.columns:
        snap["scraped_at"] = datetime.now().isoformat(timespec="seconds")
    return snap


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="chỉ crawl các hãng này")
    parser.add_argument("--skip", nargs="*", default=[], help="bỏ qua các hãng này")
    args = parser.parse_args()

    brands = list(SCRAPERS)
    if args.only:
        brands = [b for b in brands if b in args.only]
    brands = [b for b in brands if b not in args.skip]

    frames, summary = [], []
    print(f"=== Crawl {len(brands)} hãng ===")
    for brand in brands:
        try:
            df = crawl_one(brand, SCRAPERS[brand])
            frames.append(df)
            summary.append((brand, len(df), "OK"))
        except Exception as exc:
            print(f"  [{brand}] LỖI: {exc}")
            traceback.print_exc()
            summary.append((brand, 0, f"FAIL: {exc}"))

    if not frames:
        print("Không có dữ liệu nào được thu thập.")
        return

    master = pd.concat(frames, ignore_index=True, sort=False)
    master.to_csv(MASTER_CSV, index=False, encoding="utf-8-sig")

    print("\n=== TỔNG KẾT ===")
    for brand, n, status in summary:
        print(f"  {brand:14s} | {n:4d} models | {status}")
    print(f"\nMaster CSV: {MASTER_CSV} | {len(master)} dòng | {master['brand'].nunique()} hãng")


if __name__ == "__main__":
    main()