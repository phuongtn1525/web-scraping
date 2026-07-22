from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class HyosungScraper(BaseScraper):
    brand    = "hyosung"
    base_url = BRAND_URLS["hyosung"]
    def scrape(self): return []
