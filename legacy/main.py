"""LEGACY overwrite-style pipeline — do not use for canonical data (use allbrands.py).
Run from repo root: python -m legacy.main
"""
from scrapers import ALL_SCRAPERS
from utils.exporter import save_to_csv, merge_all_brands
from utils.logger import get_logger

logger = get_logger("main")

if __name__ == "__main__":
    logger.info("=== MotoVN Data Collection START ===")

    for ScraperClass in ALL_SCRAPERS:
        scraper = ScraperClass()
        logger.info(f"--- Scraping: {scraper.brand.upper()} ---")
        try:
            data = scraper.scrape()
            if data:
                save_to_csv(data, f"{scraper.brand}.csv")
            else:
                logger.warning(f"No data returned from {scraper.brand}")
        except Exception as e:
            logger.error(f"FAILED {scraper.brand}: {e}", exc_info=True)

    merge_all_brands()
    logger.info("=== MotoVN Data Collection DONE ===")