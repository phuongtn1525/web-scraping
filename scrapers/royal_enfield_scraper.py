from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class RoyalEnfieldScraper(BaseScraper):
    brand    = "royal_enfield"
    base_url = BRAND_URLS["royal_enfield"]
    def scrape(self): return []
