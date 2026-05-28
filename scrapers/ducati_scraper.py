from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class DucatiScraper(BaseScraper):
    brand    = "ducati"
    base_url = BRAND_URLS["ducati"]
    def scrape(self): return []
