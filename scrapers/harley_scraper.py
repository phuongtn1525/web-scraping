from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class HarleyScraper(BaseScraper):
    brand    = "harley"
    base_url = BRAND_URLS["harley"]
    def scrape(self): return []
