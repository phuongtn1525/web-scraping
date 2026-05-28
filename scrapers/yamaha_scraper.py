from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class YamahaScraper(BaseScraper):
    brand    = "yamaha"
    base_url = BRAND_URLS["yamaha"]
    def scrape(self): return []
