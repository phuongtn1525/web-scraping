from email.mime import text
from urllib.parse import urljoin
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)
BASE = "https://www.revzoneyamaha-motor.com.vn"


class YamahaScraper(BaseScraper):
    brand    = "yamaha"
    base_url = BRAND_URLS["yamaha"]

    SPEC_KEYWORDS = {
        "tank_liter"      : ["dung tích bình xăng", "dung tích bình"],
        "displacement_cc" : ["dung tích"],
        "horsepower_hp"   : ["công suất cực đại", "công suất tối đa"],
        "torque_nm"       : ["mô-men xoắn cực đại", "mô men xoắn cực đại", "mô-men xoắn tối đa", "mô men xoắn tối đa"],
        "weight_kg"       : ["khối lượng ướt", "trọng lượng ướt"],
        "seat_height_mm"  : ["chiều cao yên xe", "chiều cao yên", "độ cao yên"],
        "cylinders"       : ["loại động cơ", "động cơ"],
    }

    CATEGORY_KEYWORDS = {
        "adventure" : ["tenere", "wr"],
        "touring"   : ["fjr", "tracer", "touring"],
        "scrambler" : ["xs155", "xsr700", "xsr900"],
        "sport"     : ["r3", "r7", "r9", "yzf", "r15"],
        "naked"     : ["mt-03", "mt-07", "mt-09", "mt-10", "mt-15", "mt"],
    }

    EXCLUDE_KEYWORDS = [
        "nmax", "xmax", "tmax", "grand filano", "freego",
        "janus", "grande", "nozza", "alpha"
    ]

    def scrape(self) -> list[dict]:
        seen_urls = set()
        data = []

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[yamaha] Cannot fetch listing: {e}")
            return data

        cards = soup.select("div.col-3")
        logger.info(f"[yamaha] Found {len(cards)} cards total")

        for card in cards:
            record = self.empty_record()

            name_el = card.select_one("strong")
            if not name_el:
                continue

            raw_name = name_el.get_text(strip=True).split("|")[0].strip()
            record["model_name"] = clean_text(raw_name)
            if not record["model_name"]:
                continue

            name_lower = record["model_name"].lower()
            if any(kw in name_lower for kw in self.EXCLUDE_KEYWORDS):
                logger.info(f"  [skip] {record['model_name']}")
                continue

            link_el = card.select_one("a")
            href = link_el.get("href", "") if link_el else ""
            detail_url = href if href.startswith("http") else urljoin(BASE, href)

            if detail_url in seen_urls:
                logger.info(f"  [duplicate] {record['model_name']}")
                continue
            seen_urls.add(detail_url)

            price_el = card.select_one("span.fz20")
            if price_el:
                raw = price_el.get_text(strip=True)
                raw = re.sub(r"[^\d.]", "", raw)
                raw = raw.replace(".", "")
                price = float(raw) if raw else None
                record["price_vnd"] = price if price and 50_000_000 <= price <= 5_000_000_000 else None

            record["source_url"]   = detail_url
            record["availability"] = "available"
            record["category"]     = self._detect_category(href)

            if detail_url:
                specs = self._scrape_specs(detail_url)
                record.update(specs)

            logger.info(f"  → {record['model_name']:30s} | {record['price_vnd']} | {record['category']}")
            data.append(record)

        logger.info(f"[yamaha] Total: {len(data)} models")
        return data

    def _scrape_specs(self, url: str) -> dict:
        specs = {}
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)

            items = soup.select("ul li")

            if not items:
                for row in soup.select("table tr"):
                    cells = row.select("td")
                    if len(cells) >= 2:
                        label = cells[0].get_text(strip=True).lower()
                        value = cells[1].get_text(strip=True)
                        self._parse_spec_row(label, value, specs)
                return specs

            logger.info(f"    [spec] {len(items)} items | {url.rstrip('/').split('/')[-1]}")

            for item in items:
                label_el = item.select_one("strong")
                value_el = item.select_one("span")
                if not label_el or not value_el:
                    continue
                label = label_el.get_text(strip=True).lower()
                value = value_el.get_text(separator=" ", strip=True)
                self._parse_spec_row(label, value, specs)

        except Exception as e:
            logger.warning(f"[yamaha] Spec scrape failed {url}: {e}")
        return specs

    def _parse_cylinders(self, value: str):
        text = value.lower()

        # Yamaha engine family codes
        if re.search(r"\bcp2\b", text):
            return 2
        if re.search(r"\bcp3\b", text):
            return 3
        if re.search(r"\bcp4\b", text):
            return 4

        # Vietnamese patterns
        m = re.search(r"(\d+)\s*[- ]?(?:xy|xi|xì)?\s*[- ]?lanh", text)
        if m:
            return int(m.group(1))

        # English fallback
        if "single cylinder" in text or "single-cylinder" in text:
            return 1
        if "parallel twin" in text or "inline twin" in text or "twin cylinder" in text:
            return 2
        if "three-cylinder" in text or "3-cylinder" in text:
            return 3
        if "four-cylinder" in text or "inline-four" in text or "4-cylinder" in text:
            return 4

        return None
    
    def _parse_spec_row(self, label: str, value: str, specs: dict):
        for field, keywords in self.SPEC_KEYWORDS.items():
            if any(kw in label for kw in keywords):

                if field == "cylinders":
                    specs[field] = self._parse_cylinders(value)

                elif field == "horsepower_hp":
                    hp_match = re.search(r"\(~?(\d+(?:[.,]\d+)?)\s*hp\)", value.lower())
                    if hp_match:
                        specs[field] = extract_numbers(hp_match.group(1))
                    else:
                        kw_val = extract_numbers(value)
                        specs[field] = round(kw_val * 1.341) if kw_val and kw_val <= 200 else kw_val

                elif field == "displacement_cc":
                    val_clean = value.lower().replace(",", ".")
                    if "cc" in val_clean:
                        specs[field] = extract_numbers(val_clean)

                else:
                    specs[field] = extract_numbers(value)
                break

    def _detect_category(self, url: str) -> str:
        url_lower = url.lower()
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in url_lower for kw in keywords):
                return category
        return "other"