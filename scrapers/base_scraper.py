from wsgiref import headers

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

    def get(self, url: str, headers: dict | None = None) -> requests.Response:
        time.sleep(REQUEST_DELAY)
        logger.info(f"[{self.brand.upper()}] GET {url}")

        final_headers = dict(self.session.headers)
        if headers:
            final_headers.update(headers)

        resp = self.session.get(url, headers=final_headers, timeout=15)
        resp.encoding = "utf-8"
        resp.raise_for_status()
        return resp

    def empty_record(self, source_url: str = "") -> dict:
        record = {field: None for field in SCHEMA_FIELDS}
        record["brand"]      = self.brand
        record["source_url"] = source_url or self.base_url
        record["scraped_at"] = str(date.today())
        return record

    # Page types allowed in <field>_source (see the project's data-integrity rules). Fields without a
    # <field>_source column came from the record's own source_url page.
    SOURCE_TYPES = {"oem_vn", "dealer_vn", "oem_web_pdf", "oem_foreign", "static_fallback"}
    LABELLED_FIELDS = (
        "price_vnd", "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
        "weight_kg", "seat_height_mm", "tank_liter",
    )

    @classmethod
    def mark_field_source(cls, record: dict, fields, source_type: str, url: str) -> None:
        """Label where a field's value came from when it is not the record's own page,
        e.g. a fallback crawl of a foreign official page."""
        if source_type not in cls.SOURCE_TYPES:
            raise ValueError(f"unknown source_type {source_type!r}")
        for field in [fields] if isinstance(fields, str) else fields:
            record[f"{field}_source"] = source_type
            record[f"{field}_url"] = url

    @classmethod
    def fill_missing(cls, record: dict, data: dict, source_type: str, url: str) -> list[str]:
        """Copy values from a secondary page into fields the record still lacks, and label
        the spec/price ones with that page. weight_type follows weight_kg's label."""
        filled = []
        for key, value in data.items():
            if value is not None and record.get(key) in (None, "", 0):
                record[key] = value
                filled.append(key)
        labelled = [k for k in filled if k in cls.LABELLED_FIELDS]
        if labelled:
            cls.mark_field_source(record, labelled, source_type, url)
        return filled

    @staticmethod
    def default_weight_type(records: list[dict]) -> int:
        """Scrapers that don't read wet/dry from the label leave weight_type empty; mark those
        weights "unspecified" (the page's generic weight) so weight_kg never lacks a type."""
        n = 0
        for r in records:
            if r.get("weight_kg") not in (None, "") and not r.get("weight_type"):
                r["weight_type"] = "unspecified"
                n += 1
        return n

    @staticmethod
    def warn_same_price(records: list[dict], brand: str, min_cc_gap: float = 50) -> list[tuple]:
        """Warn when models of clearly different displacement share an identical price —
        the usual symptom of prices paired to the wrong model (project data rules)."""
        by_price = {}
        for r in records:
            price, cc = r.get("price_vnd"), r.get("displacement_cc")
            if isinstance(price, (int, float)) and isinstance(cc, (int, float)):
                by_price.setdefault(price, []).append(r)
        hits = []
        for price, group in by_price.items():
            ccs = [r["displacement_cc"] for r in group]
            if len(group) > 1 and max(ccs) - min(ccs) > min_cc_gap:
                names = ", ".join(f"{r.get('model_name')} ({r['displacement_cc']}cc)" for r in group)
                logger.warning(f"[{brand}] same price {price:,.0f} for different displacement: {names}")
                hits.append((price, names))
        return hits

    @abstractmethod
    def scrape(self) -> list[dict]:
        pass