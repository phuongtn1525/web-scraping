from urllib.parse import urljoin
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)
BASE = "https://www.kawasaki-motors.vn"


class KawasakiScraper(BaseScraper):
    brand    = "kawasaki"
    base_url = BRAND_URLS["kawasaki"]

    SPEC_KEYWORDS = {
        "displacement_cc" : ["dung tích động cơ"],
        "horsepower_hp"   : ["công suất cực đại"],
        "torque_nm"       : ["mô-men xoắn cực đại"],
        "weight_kg"       : ["trọng lượng"],
        "seat_height_mm"  : ["chiều cao yên"],
        "tank_liter"      : ["dung tích bình xăng"],
        "cylinders"       : ["loại động cơ"],
    }

    CATEGORY_KEYWORDS = {
        "sport"     : ["ninja", "zx", "sport"],
        "naked"     : ["z", "naked"],
        "adventure" : ["versys", "klx", "kle", "adventure"],
        "touring"   : ["concours", "touring"],
        "cruiser"   : ["vulcan", "eliminator", "cruiser"],
        "retro"     : ["w175", "w230", "w800", "meguro", "z650rs", "retro"],
    }

    def scrape(self) -> list[dict]:
        data = []
        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[kawasaki] Cannot fetch listing: {e}")
            return data

        cards = soup.select("div.apparelContainer.card a")
        logger.info(f"[kawasaki] Found {len(cards)} cards")

        for card in cards:
            record = self.empty_record()

            name_el = card.select_one("div.headFour")
            record["model_name"] = clean_text(name_el.get_text()) if name_el else ""
            if not record["model_name"]:
                continue

            href = card.get("href", "")
            detail_url = urljoin(BASE, href) if href else ""
            record["source_url"]   = detail_url
            record["availability"] = "available"
            record["category"]     = self._detect_category(href)

            if detail_url:
                specs = self._scrape_specs(detail_url)
                record.update(specs)

            logger.info(f"  → {record['model_name']:35s} | {record['price_vnd']} | {record['category']}")
            data.append(record)

        logger.info(f"[kawasaki] Total: {len(data)} models")
        return data

    def _scrape_specs(self, url: str) -> dict:
        specs = {}
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)

            price_el = soup.select_one("div.headThree")
            if price_el:
                raw = price_el.get_text(strip=True)
                raw = re.sub(r"[^\d.,]", "", raw)
                specs["price_vnd"] = extract_numbers(raw)

            rows = soup.select("table.specTable tr")
            logger.info(f"    [spec] {len(rows)} rows | {url.split('/')[-1]}")

            for row in rows:
                cells = row.select("td")
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(strip=True).lower()
                value = cells[1].get_text(strip=True)

                for field, keywords in self.SPEC_KEYWORDS.items():
                    if any(kw in label for kw in keywords):

                        if field == "cylinders":
                            cyl_map = {"đơn": 1, "đôi": 2, "ba": 3, "bốn": 4, "sáu": 6}
                            val_lower = value.lower()
                            matched = next(
                                (n for word, n in cyl_map.items() if word in val_lower),
                                None
                            )
                            if not matched:
                                m = re.search(r"(\d+)\s*x[yi].?lanh", val_lower)
                                matched = int(m.group(1)) if m else None
                            specs[field] = matched

                        elif field == "horsepower_hp":
                            # Kawasaki ghi: "33,4 kW {45 PS} / 9.000 rpm"
                            # Ưu tiên lấy PS trong {}
                            ps_match = re.search(r"\{(\d+(?:[.,]\d+)?)\s*[Pp][Ss]\}", value)
                            if ps_match:
                                specs[field] = extract_numbers(ps_match.group(1))
                            else:
                                kw = extract_numbers(value)
                                specs[field] = round(kw * 1.341) if kw and kw <= 200 else kw

                        else:
                            specs[field] = extract_numbers(value)
                        break

        except Exception as e:
            logger.warning(f"[kawasaki] Spec scrape failed {url}: {e}")
        return specs

    def _detect_category(self, url: str) -> str:
        url_lower = url.lower()
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in url_lower for kw in keywords):
                return category
        return "other"