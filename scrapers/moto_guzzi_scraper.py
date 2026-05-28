from scrapers.base_scraper import BaseScraper
from utils.logger import get_logger
from config.settings import BRAND_URLS
logger = get_logger(__name__)
class MotoGuzziScraper(BaseScraper):
    brand    = "moto_guzzi"
    base_url = BRAND_URLS["moto_guzzi"]
    def scrape(self): return []
