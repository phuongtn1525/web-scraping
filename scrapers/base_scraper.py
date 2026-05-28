import requests
import time
from abc import ABC, abstractmethod
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from config.settings import HEADERS, REQUEST_DELAY, SCHEMA_FIELDS
from utils.logger import get_logger
from datetime import date

logger = get_logger(__name__)


class BaseScraper(ABC):
    brand    : str = "unknown"
    base_url : str = ""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        retry = Retry(total=3, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503])
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://",  HTTPAdapter(max_retries=retry))

    def get(self, url: str) -> requests.Response:
        time.sleep(REQUEST_DELAY)
        logger.info(f"[{self.brand.upper()}] GET {url}")
        resp = self.session.get(url, timeout=15)
        resp.encoding = "utf-8"
        resp.raise_for_status()
        return resp

    def empty_record(self, source_url: str = "") -> dict:
        record = {field: None for field in SCHEMA_FIELDS}
        record["brand"]      = self.brand
        record["source_url"] = source_url or self.base_url
        record["scraped_at"] = str(date.today())
        return record

    @abstractmethod
    def scrape(self) -> list[dict]:
        pass