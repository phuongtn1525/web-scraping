from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class TriumphScraper(BaseScraper):
    brand    = "triumph"
    base_url = BRAND_URLS["triumph"]
    def scrape(self): return []
