from urllib.parse import urljoin
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS

logger = get_logger(__name__)
BASE = "https://www.honda.com.vn"


class HondaScraper(BaseScraper):
    brand    = "honda"
    base_url = BRAND_URLS["honda"]

    SPEC_KEYWORDS = {
        "displacement_cc" : ["dung tích xy-lanh", "dung tích xi-lanh"],
        "horsepower_hp"   : ["công suất tối đa"],
        "torque_nm"       : ["moment cực đại", "mô-men xoắn"],
        "weight_kg"       : ["khối lượng bản thân", "khối lượng"],
        "seat_height_mm"  : ["độ cao yên", "chiều cao yên"],
        "tank_liter"      : ["dung tích bình xăng", "dung tích bình"],
        "cylinders"       : ["loại động cơ"],
    }

    CATEGORY_KEYWORDS = {
        "touring"   : ["gold-wing", "touring"],
        "adventure" : ["africa", "transalp", "adventure", "nx500"],
        "sport"     : ["cbr", "fireblade"],
        "cruiser"   : ["rebel", "cruiser"],
        "naked"     : ["cb", "hornet"],
        "scrambler" : ["cl"],
    }

    def scrape(self) -> list[dict]:
        data = []
        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[honda] Cannot fetch listing: {e}")
            return data

        cards = soup.select("a.category-item-content")
        logger.info(f"[honda] Found {len(cards)} cards total")

        for card in cards:
            href = card.get("href", "")

            if "category=4" not in href:
                continue

            record = self.empty_record()

            name_el = card.select_one("div.nameAndColor h3")
            record["model_name"] = clean_text(name_el.get_text()) if name_el else ""
            if not record["model_name"]:
                continue

            price_el = card.select_one("div.price span")
            if price_el:
                raw = price_el.get_text(strip=True).replace(".", "").replace(",", "")
                record["price_vnd"] = extract_numbers(raw)

            detail_url = urljoin(BASE, href)
            record["source_url"]   = detail_url
            record["availability"] = "available"

            record["category"] = self._detect_category(href)

            specs = self._scrape_specs(detail_url)
            record.update(specs)

            logger.info(f"  → {record['model_name']:35s} | {record['price_vnd']} | {record['category']}")
            data.append(record)

        logger.info(f"[honda] Total big bikes: {len(data)}")
        return data

    def _scrape_specs(self, url: str) -> dict:
        specs = {}
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)

            rows = soup.select("div.row.spec-item")
            logger.info(f"    [spec] Found {len(rows)} spec rows at {url.split('/')[-1]}")

            for row in rows:
                label_el = row.select_one("div.spec-item-label")
                value_el = row.select_one("div.spec-item-value p")
                if not label_el or not value_el:
                    continue

                label = label_el.get_text(strip=True).lower()
                value = value_el.get_text(separator=" ", strip=True)

                for field, keywords in self.SPEC_KEYWORDS.items():
                    if any(kw in label for kw in keywords):

                        if field == "cylinders":
                            import re
                            match = re.search(r"(\d+)\s*x[yi].?lanh", value.lower())
                            specs[field] = int(match.group(1)) if match else None

                        elif field == "horsepower_hp":
                            kw = extract_numbers(value)
                            if kw:
                                specs[field] = round(kw * 1.341) if kw <= 200 else round(kw)
                            else:
                                specs[field] = None

                        else:
                            specs[field] = extract_numbers(value)
                        break

        except Exception as e:
            logger.warning(f"[honda] Spec scrape failed {url}: {e}")
        return specs

    def _detect_category(self, url: str) -> str:
        url_lower = url.lower()
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in url_lower for kw in keywords):
                return category
        return "other"