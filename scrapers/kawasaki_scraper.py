from urllib.parse import urljoin

from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)
BASE = "https://www.kawasaki-motors.vn/vi-vn"
US_GALLON_TO_LITER = 3.785411784


class KawasakiScraper(BaseScraper):
    brand = "kawasaki"
    base_url = BRAND_URLS["kawasaki"]

    SPEC_KEYWORDS = {
        "displacement_cc": ["dung tích động cơ"],
        "horsepower_hp": ["công suất cực đại"],
        "torque_nm": ["mô-men xoắn cực đại"],
        "weight_kg": ["trọng lượng"],
        "seat_height_mm": ["chiều cao yên"],
        "tank_liter": ["dung tích bình xăng"],
        "cylinders": ["loại động cơ"],
    }

    CATEGORY_KEYWORDS = {
        "touring": ["versys 650", "concours", "touring"],
        "adventure": ["klx", "kle", "adventure"],
        "cruiser": ["vulcan", "eliminator", "cruiser"],
        "retro": ["w175", "w230", "w800", "meguro", "z650rs", "retro"],
        "naked": ["z-h2", "z900", "z1100", "z650 ", "z500", "naked"],
        "sport": ["ninja", "zx"],
    }

    FALLBACK_SPEC_URLS = {
        "w175": "https://www.kawasaki.com/en-us/motorcycle/w/retro-classic/w175/2026-w175-ltd",
    }

    FALLBACK_STATIC_SPECS = {
        "w175": {
            "tank_liter": 12.1,
        },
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
            record["source_url"] = detail_url
            record["availability"] = "available"
            record["category"] = self._detect_category(href)

            if detail_url:
                specs = self._scrape_specs(detail_url)
                record.update(specs)

            logger.info(
                f"  → {record['model_name']:35s} | "
                f"{record['price_vnd']} | "
                f"{record['category']}"
            )
            data.append(record)

        self._crosscheck_maxmoto(data)
        logger.info(f"[kawasaki] Total: {len(data)} models")
        return data

    # Price comes from kawasaki-motors.vn (covers every model). MaxMoto (dealer) lists only a
    # subset, so it is a cross-check only: warn when its regular price differs, never overwrite.
    MAXMOTO_URL = "https://maxmoto.vn/product-category/kawasaki/"

    @staticmethod
    def _price_key(name: str) -> str:
        name = re.sub(r"\bkawasaki\b|\b20\d\d\b", "", name.lower())
        return re.sub(r"[^a-z0-9]", "", name)

    def _crosscheck_maxmoto(self, data: list[dict]) -> None:
        dealer, url = {}, self.MAXMOTO_URL
        try:
            while url:
                soup = make_soup(self.get(url).text)
                for card in soup.select("div.product-item-wrap"):
                    name_el = card.select_one(".product-info h3")
                    # Regular price: the struck-through one when on sale, else the only one.
                    price_el = card.select_one(".price del bdi") or card.select_one(".price bdi")
                    if not (name_el and price_el):
                        continue
                    # "151.000.000 ₫" — integer VND, so keep digits only
                    digits = re.sub(r"\D", "", price_el.get_text())
                    if digits:
                        dealer[self._price_key(name_el.get_text())] = float(digits)
                nxt = soup.select_one("a.next.page-numbers")
                url = nxt.get("href") if nxt else None
        except Exception as e:
            logger.warning(f"[kawasaki] MaxMoto cross-check skipped: {e}")
            return

        matched = 0
        for r in data:
            mm = dealer.get(self._price_key(r["model_name"]))
            if mm is None or not isinstance(r.get("price_vnd"), (int, float)):
                continue
            matched += 1
            if abs(mm - r["price_vnd"]) >= 1000:
                logger.warning(
                    f"[kawasaki] price mismatch {r['model_name']}: OEM {r['price_vnd']:,.0f} vs MaxMoto {mm:,.0f}"
                )
        logger.info(f"[kawasaki] MaxMoto cross-check: {matched} models compared")

    def _scrape_specs(self, url: str) -> dict:
        specs = {}

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)

            price_el = None
            for el in soup.select("div.headThree"):
                text = el.get_text(strip=True)
                if any(c.isdigit() for c in text):
                    price_el = el
                    break

            if price_el:
                raw = price_el.get_text(strip=True)
                raw = raw.split("-")[0].strip()
                raw = re.sub(r"[^\d.]", "", raw)
                raw = raw.replace(".", "")
                price = float(raw) if raw else None
                specs["price_vnd"] = price if price and 50_000_000 <= price <= 5_000_000_000 else None

            rows = soup.select("table.specTable tr")
            logger.info(f"    [spec] {len(rows)} rows | {url.split('/')[-1]}")

            for row in rows:
                cells = row.select("td")
                if len(cells) < 2:
                    continue

                label = cells[0].get_text(strip=True).lower()
                value = cells[1].get_text(strip=True)

                # The page lists up to three weights ("Trọng lượng*" = kerb incl. fuel,
                # "Ước Tính Trọng Lượng Khô**", "Trọng lượng không kể nhiên liệu") and the
                # last one is often "Đang cập nhật" — pick by type, never let a blank win.
                if "trọng lượng" in label:
                    self._apply_weight(specs, label, value)
                    continue

                for field, keywords in self.SPEC_KEYWORDS.items():
                    if any(kw in label for kw in keywords):
                        self._apply_spec_value(specs, field, value)
                        break

        except Exception as e:
            logger.warning(f"[kawasaki] Spec scrape failed {url}: {e}")

        self._apply_fallback_specs(url, specs)
        return specs

    def _apply_spec_value(self, specs: dict, field: str, value: str):
        if field == "cylinders":
            cyl_map = {"đơn": 1, "đôi": 2, "ba": 3, "bốn": 4, "sáu": 6}
            val_lower = value.lower()
            matched = next((n for word, n in cyl_map.items() if word in val_lower), None)
            if not matched:
                m = re.search(r"(\d+)\s*x[yi].?lanh", val_lower)
                matched = int(m.group(1)) if m else None
            specs[field] = matched
            return

        if field == "horsepower_hp":
            ps_match = re.search(r"\{(\d+(?:[.,]\d+)?)\s*[Pp][Ss]\}", value)
            if ps_match:
                specs[field] = extract_numbers(ps_match.group(1))
            else:
                kw = extract_numbers(value)
                specs[field] = round(kw * 1.341) if kw and kw <= 200 else kw
            return

        specs[field] = extract_numbers(value)

    # wet (kerb, with fuel) > wet without fuel > dry — wet overrides dry (project data rules)
    WEIGHT_PRIORITY = {"wet": 3, "wet_no_fuel": 2, "dry": 1}

    def _apply_weight(self, specs: dict, label: str, value: str):
        kg = extract_numbers(value)
        if not kg:
            return
        if "khô" in label:
            wtype = "dry"
        elif "không kể nhiên liệu" in label:
            wtype = "wet_no_fuel"
        else:
            wtype = "wet"
        old = self.WEIGHT_PRIORITY.get(specs.get("weight_type"), 0)
        if self.WEIGHT_PRIORITY[wtype] > old:
            specs["weight_kg"] = kg
            specs["weight_type"] = wtype

    def _apply_fallback_specs(self, source_url: str, specs: dict):
        model_key = self._fallback_model_key(source_url)
        if not model_key:
            return

        if specs.get("tank_liter") not in (None, "", 0):
            return

        fallback_url = self.FALLBACK_SPEC_URLS.get(model_key)
        fallback_specs = self._scrape_us_fallback_specs(model_key)
        source_type = "oem_foreign"
        if not fallback_specs:
            fallback_specs = self.FALLBACK_STATIC_SPECS.get(model_key, {})
            source_type = "static_fallback"

        for key, value in fallback_specs.items():
            if specs.get(key) in (None, "", 0) and value not in (None, "", 0):
                specs[key] = value
                self.mark_field_source(specs, key, source_type, fallback_url)

    def _fallback_model_key(self, source_url: str):
        target = (source_url or "").lower()
        if "w175" in target:
            return "w175"
        return None

    def _scrape_us_fallback_specs(self, model_key: str) -> dict:
        fallback_url = self.FALLBACK_SPEC_URLS.get(model_key)
        if not fallback_url:
            return {}

        try:
            resp = self.get(fallback_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[kawasaki] Fallback scrape failed {fallback_url}: {e}")
            return {}

        text = clean_text(soup.get_text(" ", strip=True))
        specs = {}

        tank_gal = self._parse_fuel_capacity_gal(text)
        if tank_gal:
            specs["tank_liter"] = round(tank_gal * US_GALLON_TO_LITER, 1)

        return specs

    def _parse_fuel_capacity_gal(self, text: str):
        if not text:
            return None

        text_lower = text.lower()
        patterns = [
            r"fuel\s+capacity\s*:?\s*(\d+(?:[.,]\d+)?)\s*gal",
            r"fuel\s+tank\s+capacity\s*:?\s*(\d+(?:[.,]\d+)?)\s*gal",
            r"(\d+(?:[.,]\d+)?)\s*gal(?:lon)?s?\s+fuel\s+capacity",
        ]

        for pattern in patterns:
            match = re.search(pattern, text_lower, flags=re.I)
            if match:
                return self._to_number(match.group(1))

        return None

    def _to_number(self, value: str):
        if value is None:
            return None

        value = str(value).strip().replace(",", ".")
        try:
            number = float(value)
        except ValueError:
            return None

        return int(number) if number.is_integer() else number

    def _detect_category(self, url: str) -> str:
        url_lower = url.lower()
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in url_lower for kw in keywords):
                return category
        return "other"
