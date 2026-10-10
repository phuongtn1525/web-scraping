from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import io
import re

logger = get_logger(__name__)

BASE = "https://www.royalenfield.com"
DEFAULT_URL = "https://www.royalenfield.com/vn/vi/motorcycles/"


class RoyalEnfieldScraper(BaseScraper):


    brand = "royal_enfield"
    base_url = BRAND_URLS.get("royal_enfield", DEFAULT_URL)

    SPEC_FIELDS = (
        "displacement_cc",
        "cylinders",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    )

    CATEGORY_KEYWORDS = {
        "adventure": ["himalayan"],
        "cruiser": ["super-meteor", "meteor"],
        "classic": ["classic"],
        "naked": ["guerrilla", "hunter"],
    }

    # Price must be VND. This prevents foreign MSRP from leaking into price_vnd.
    PRICE_SELECTORS = [
        ".bike-var-price",                         # Guerrilla / Himalayan variant slider
        ".variants__mcPrice",                      # Hunter variant price
        ".variants__onRoadPrice__price",           # Hunter wrapper
        ".variants__onRoadPrice",                  # broader fallback
    ]

    SPEC_ROW_SELECTOR = ".ts-detail__container__ts-content__each__cont__row__col__each"
    SPEC_TITLE_SELECTOR = ".ts-detail__container__ts-content__each__cont__row__col__each__title"
    SPEC_VALUE_SELECTOR = ".ts-detail__container__ts-content__each__cont__row__col__each__dic"

    SPEC_KEYWORDS = {
        "tank_liter": [
            "fuel capacity",
            "fuel tank capacity",
            "petrol capacity",
        ],
        "displacement_cc": [
            "displacement",
            "engine capacity",
            "DISPLACEMENT",
        ],
        "horsepower_hp": [
            "maximum power",
            "max power",
            "power",
        ],
        "torque_nm": [
            "maximum torque",
            "max torque",
            "torque",
        ],
        "weight_kg": [
            "kerb weight",
            "curb weight",
            "wet weight",
            "weight in running order",
        ],
        "dry_weight_kg": [
            "dry weight",
        ],
        "seat_height_mm": [
            "seat height",
            "saddle height",
        ],
        "cylinders": [
            "engine type",
            "type",
        ],
    }

    # Official foreign fallback sources for specs only.
    # Use this when the Vietnam page has price/model info but does not expose specs.
    FOREIGN_SPEC_FALLBACKS = {
        "new-himalayan": [
            ("IN", "https://www.royalenfield.com/in/en/motorcycles/new-himalayan/"),
        ],
        # VN page's "TẢI VỀ BẢNG THÔNG SỐ KỸ THUẬT" button has href="#" since 2026-08.
        "classic-350": [
            ("IN", "https://www.royalenfield.com/in/en/motorcycles/classic-350/"),
        ],
    }

    def scrape(self) -> list[dict]:
        data = []
        seen_urls = set()

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[royal_enfield] Cannot fetch listing: {e}")
            return data

        cards = soup.select("div.product-image-card")
        logger.info(f"[royal_enfield] Found {len(cards)} cards total")

        for card in cards:
            link_el = card.select_one("a.redirectionPath[href*='/motorcycles/']")
            name_el = card.select_one("h3")

            if not link_el or not name_el:
                continue

            href = link_el.get("href", "").strip()
            detail_url = self._normalize_url(self._absolute_url(href))

            if not detail_url or detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            record = self.empty_record()
            model_name = clean_text(name_el.get_text(" ", strip=True))

            if not model_name:
                continue

            record["model_name"] = model_name
            record["source_url"] = detail_url
            record["availability"] = "available"
            record["category"] = self._detect_category(detail_url, model_name)

            detail_data = self._scrape_vn_detail(detail_url, model_name)
            record.update(detail_data)

            self._log_missing_specs(record, detail_url)

            logger.info(
                f"  → {record.get('model_name'):30s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('category')} | "
                f"spec_market={record.get('spec_source_market')}"
            )

            data.append(record)

        logger.info(f"[royal_enfield] Total: {len(data)} models")
        return data

    def _scrape_vn_detail(self, url: str, model_name: str | None = None) -> dict:
        data = {}

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[royal_enfield] Cannot fetch VN detail {url}: {e}")
            return data

        slug = self._slug_from_url(url)

        price = self._scrape_vnd_price(soup)
        if price:
            data["price_vnd"] = price

        html_specs = self._scrape_specs_from_html(soup)
        self._fill_missing_specs(
            data=data,
            specs=html_specs,
            market="VN",
            source_url=url,
            source_type="html",
        )

        pdf_url = self._find_spec_pdf_url(soup)
        if pdf_url:
            data["spec_pdf_url"] = pdf_url
            pdf_specs = self._scrape_specs_from_pdf(pdf_url)
            self._fill_missing_specs(
                data=data,
                specs=pdf_specs,
                market="VN",
                source_url=pdf_url,
                source_type="pdf",
            )
        else:
            logger.info(f"[royal_enfield] No VN spec PDF found: {url}")

        # If Vietnam page has incomplete specs, fallback to official foreign specs.
        if self._missing_spec_fields(data):
            self._apply_foreign_spec_fallback(data, model_name=model_name, vn_url=url)

        return data

    def _apply_foreign_spec_fallback(self, data: dict, model_name: str | None, vn_url: str):
        candidates = self._foreign_candidates(model_name=model_name, vn_url=vn_url)

        if not candidates:
            return

        missing_before = self._missing_spec_fields(data)
        logger.info(
            f"[royal_enfield] Foreign spec fallback needed for {vn_url}: "
            f"{', '.join(missing_before)}"
        )

        for market, foreign_url in candidates:
            if not self._missing_spec_fields(data):
                break

            specs, spec_source_url, pdf_url = self._scrape_specs_only_from_page(foreign_url)

            if pdf_url and not data.get("spec_pdf_url"):
                data["spec_pdf_url"] = pdf_url

            added = self._fill_missing_specs(
                data=data,
                specs=specs,
                market=market,
                source_url=spec_source_url or foreign_url,
                source_type="official_foreign_fallback",
            )

            if added:
                data["spec_fallback_url"] = spec_source_url or foreign_url
                data["spec_fallback_market"] = market
                logger.info(
                    f"[royal_enfield] Added foreign specs from {market}: "
                    f"{', '.join(added)}"
                )

    def _scrape_specs_only_from_page(self, url: str) -> tuple[dict, str | None, str | None]:
        """
        Crawl specs from a page without touching price.
        Used for official foreign fallback pages.
        """
        specs = {}
        source_url = None
        pdf_url = None

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[royal_enfield] Cannot fetch fallback spec page {url}: {e}")
            return specs, source_url, pdf_url

        html_specs = self._scrape_specs_from_html(soup)
        if html_specs:
            specs.update(html_specs)
            source_url = url

        pdf_url = self._find_spec_pdf_url(soup)
        if pdf_url:
            pdf_specs = self._scrape_specs_from_pdf(pdf_url)
            # PDF fills missing fields from HTML, if both exist.
            for key, value in pdf_specs.items():
                if value is not None and specs.get(key) in (None, "", 0):
                    specs[key] = value
            source_url = pdf_url

        return specs, source_url, pdf_url

    def _scrape_vnd_price(self, soup):
        prices = []

        for selector in self.PRICE_SELECTORS:
            for price_el in soup.select(selector):
                raw = price_el.get_text(" ", strip=True)
                price = self._parse_price_vnd(raw)
                if price:
                    prices.append(price)

        if not prices:
            # Fallback on visible text.
            text = soup.get_text(" ", strip=True)
            for raw in re.findall(r"VND\s*[\d,.\s]+\*?", text, flags=re.I):
                price = self._parse_price_vnd(raw)
                if price:
                    prices.append(price)

        if not prices:
            # Fallback on raw HTML, because sometimes hidden blocks still exist there.
            html = str(soup)
            for raw in re.findall(r"VND\s*[\d,.\s]+\*?", html, flags=re.I):
                price = self._parse_price_vnd(raw)
                if price:
                    prices.append(price)

        return min(prices) if prices else None

    def _parse_price_vnd(self, raw: str):
        if not raw or not re.search(r"\bVND\b", raw, flags=re.I):
            return None

        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None

        price = float(digits)
        return price if 50_000_000 <= price <= 5_000_000_000 else None

    def _scrape_specs_from_html(self, soup) -> dict:
        specs = {}
        rows = soup.select(self.SPEC_ROW_SELECTOR)
        logger.info(f"    [html spec] rows={len(rows)}")

        for row in rows:
            title_el = row.select_one(self.SPEC_TITLE_SELECTOR)
            value_el = row.select_one(self.SPEC_VALUE_SELECTOR)

            if not title_el or not value_el:
                continue

            label = clean_text(title_el.get_text(" ", strip=True))
            value = clean_text(value_el.get_text(" ", strip=True))

            if label and value:
                self._parse_spec_pair(label, value, specs)

        return specs

    def _find_spec_pdf_url(self, soup):
        selectors = [
            "a.spec-dl-btn[href$='.pdf']",
            "a.downloadspec--cta[href$='.pdf']",
            "a[href$='.pdf']",
        ]

        for selector in selectors:
            for link in soup.select(selector):
                text = link.get_text(" ", strip=True).lower()
                href = link.get("href", "").strip()
                href_lower = href.lower()

                if not href:
                    continue

                if (
                    selector != "a[href$='.pdf']"
                    or "thông số" in text
                    or "technical" in href_lower
                    or "spec" in href_lower
                ):
                    return self._absolute_url(href)

        return None

    def _scrape_specs_from_pdf(self, pdf_url: str) -> dict:
        specs = {}

        try:
            import pdfplumber
        except ImportError:
            logger.warning(
                "[royal_enfield] Missing pdfplumber. Install with: pip install pdfplumber"
            )
            return specs

        try:
            resp = self.get(pdf_url)
            pdf_bytes = io.BytesIO(resp.content)

            text_parts = []
            with pdfplumber.open(pdf_bytes) as pdf:
                logger.info(
                    f"    [pdf spec] pages={len(pdf.pages)} | {pdf_url.split('/')[-1]}"
                )

                for index, page in enumerate(pdf.pages, start=1):
                    page_text = page.extract_text(x_tolerance=2, y_tolerance=3) or ""
                    logger.info(f"    [pdf spec] page={index} text_len={len(page_text)}")
                    text_parts.append(page_text)

            full_text = self._normalize_text("\n".join(text_parts))
            specs.update(self._parse_specs_from_text(full_text))

        except Exception as e:
            logger.warning(f"[royal_enfield] PDF spec scrape failed {pdf_url}: {e}")

        return specs

    def _parse_specs_from_text(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text_upper = self._normalize_text(text).upper()

        engine_type = self._regex_value(
            text_upper,
            r"\b(?:ENGINE\s+)?TYPE\s+(.+?)(?=\n|BORE|DISPLACEMENT|COMPRESSION|MAXIMUM|IDLE|STARTING|LUBRICATION|CLUTCH|GEARBOX|FUEL)",
        )
        if engine_type:
            cylinders = self._parse_cylinders(engine_type)
            if cylinders:
                specs["cylinders"] = cylinders

        displacement_value = self._regex_value(
            text_upper,
            r"\bDISPLACEMENT\s+(.+?)(?=\n|COMPRESSION|MAXIMUM|IDLE|STARTING|LUBRICATION|CLUTCH|GEARBOX)",
        )
        if displacement_value:
            displacement = self._parse_displacement_cc(displacement_value)
            if displacement:
                specs["displacement_cc"] = displacement

        power_value = self._regex_value(
            text_upper,
            r"\bMAXIMUM POWER\s+(.+?)(?=\n|MAXIMUM TORQUE|IDLE|STARTING|LUBRICATION|CLUTCH|GEARBOX)",
        )
        if power_value:
            power = self._parse_power_hp(power_value)
            if power:
                specs["horsepower_hp"] = power

        torque_value = self._regex_value(
            text_upper,
            r"\bMAXIMUM TORQUE\s+(.+?)(?=\n|IDLE|STARTING|LUBRICATION|CLUTCH|GEARBOX)",
        )
        if torque_value:
            torque = self._parse_torque_nm(torque_value)
            if torque:
                specs["torque_nm"] = torque

        seat_value = self._regex_value(
            text_upper,
            r"\bSEAT HEIGHT\s+(.+?)(?=\n|GROUND|DRY|KERB|CURB|WET|PAYLOAD|FUEL|BRAKES|TYRES|TIRES)",
        )
        if seat_value:
            seat_height = self._parse_length_mm(seat_value)
            if seat_height:
                specs["seat_height_mm"] = seat_height

        weight_value = self._regex_value(
            text_upper,
            r"\b(?:KERB|CURB|WET) WEIGHT(?:\s*\([^)]*\))?\s+(.+?)(?=\n|PAYLOAD|FUEL|BRAKES|TYRES|TIRES|ABS)",
        )
        if not weight_value:
            weight_value = self._regex_value(
                text_upper,
                r"\bDRY WEIGHT\s+(.+?)(?=\n|KERB|CURB|WET|PAYLOAD|FUEL|BRAKES|TYRES|TIRES|ABS)",
            )
        if weight_value:
            weight = self._parse_weight_kg(weight_value)
            if weight:
                specs["weight_kg"] = weight

        tank_value = self._regex_value(
            text_upper,
            r"\bFUEL (?:TANK )?CAPACITY\s+(.+?)(?=\n|BRAKES|TYRES|TIRES|ELECTRICAL|ABS|LIGHTING)",
        )
        if tank_value:
            tank = self._parse_fuel_liter(tank_value)
            if tank:
                specs["tank_liter"] = tank

        return specs

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)
        value_lower = value_clean.lower()

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["cylinders"]):
            cylinders = self._parse_cylinders(value_lower)
            if cylinders:
                specs["cylinders"] = cylinders
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["displacement_cc"]):
            displacement = self._parse_displacement_cc(value_clean)
            if displacement:
                specs["displacement_cc"] = displacement
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["horsepower_hp"]):
            power = self._parse_power_hp(value_clean)
            if power:
                specs["horsepower_hp"] = power
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["torque_nm"]):
            torque = self._parse_torque_nm(value_clean)
            if torque:
                specs["torque_nm"] = torque
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["seat_height_mm"]):
            seat_height = self._parse_length_mm(value_clean)
            if seat_height:
                specs["seat_height_mm"] = seat_height
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["weight_kg"]):
            weight = self._parse_weight_kg(value_clean)
            if weight:
                specs["weight_kg"] = weight
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["dry_weight_kg"]):
            if not specs.get("weight_kg"):
                weight = self._parse_weight_kg(value_clean)
                if weight:
                    specs["weight_kg"] = weight
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["tank_liter"]):
            tank = self._parse_fuel_liter(value_clean)
            if tank:
                specs["tank_liter"] = tank
            return

    def _fill_missing_specs(
        self,
        data: dict,
        specs: dict,
        market: str,
        source_url: str,
        source_type: str,
    ) -> list[str]:
        added = []

        for key in self.SPEC_FIELDS:
            value = specs.get(key)
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value
                added.append(key)

        if not added:
            return added

        # Per-field provenance. VN HTML is the record's own page and needs no label.
        if source_type == "official_foreign_fallback":
            self.mark_field_source(data, added, "oem_foreign", source_url)
        elif source_type == "pdf":
            self.mark_field_source(data, added, "oem_web_pdf", source_url)

        self._append_source_value(data, "spec_source_market", market)
        self._append_source_value(data, "spec_source_type", source_type)
        self._append_source_value(data, "spec_source_url", source_url)

        return added

    def _missing_spec_fields(self, data: dict) -> list[str]:
        return [key for key in self.SPEC_FIELDS if data.get(key) in (None, "")]

    def _log_missing_specs(self, record: dict, url: str):
        missing = self._missing_spec_fields(record)
        if missing:
            logger.warning(
                f"[royal_enfield] Missing specs for {url}: {', '.join(missing)}"
            )

    def _foreign_candidates(self, model_name: str | None, vn_url: str):
        keys = []
        slug = self._slug_from_url(vn_url)
        if slug:
            keys.append(slug)

        if model_name:
            name_key = self._slugify(model_name)
            keys.append(name_key)
            # New Himalayan 450 usually maps to US Himalayan 450.
            if "himalayan" in name_key:
                keys.extend(["new-himalayan", "himalayan", "himalayan-450"])

        candidates = []
        seen = set()

        for key in keys:
            for market, url in self.FOREIGN_SPEC_FALLBACKS.get(key, []):
                token = (market, url)
                if token not in seen:
                    candidates.append(token)
                    seen.add(token)

        return candidates

    def _parse_displacement_cc(self, value: str):
        value_lower = value.lower().replace(",", ".")

        cc_match = re.search(r"(\d+(?:\.\d+)?)\s*cc\b", value_lower)
        if cc_match:
            return self._number_to_int_or_float(cc_match.group(1))

        # Some official specs use cubic centimeters wording.
        cm3_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:cm3|cm\^3|cubic centimeters)", value_lower)
        if cm3_match:
            return self._number_to_int_or_float(cm3_match.group(1))

        return None

    def _parse_power_hp(self, value: str):
        value_lower = value.lower().replace(",", ".")

        hp_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hp|bhp|ps)\b", value_lower)
        if hp_match:
            return self._number_to_int_or_float(hp_match.group(1))

        kw_match = re.search(r"(\d+(?:\.\d+)?)\s*kw\b", value_lower)
        if kw_match:
            kw = float(kw_match.group(1))
            return round(kw * 1.34102, 1)

        return None

    def _parse_torque_nm(self, value: str):
        value_lower = value.lower().replace(",", ".")

        nm_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:n\s*[.\-•]?\s*m|nm)\b",
            value_lower,
        )
        if nm_match:
            return self._number_to_int_or_float(nm_match.group(1))

        lbft_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lb\.?\s*ft|lb-ft|ft-lb)", value_lower)
        if lbft_match:
            lbft = float(lbft_match.group(1))
            return round(lbft * 1.35582, 1)

        return None

    def _parse_length_mm(self, value: str):
        value_lower = value.lower().replace(",", ".")

        mm_match = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", value_lower)
        if mm_match:
            return self._number_to_int_or_float(mm_match.group(1))

        inch_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:in|inch|inches)\b", value_lower)
        if inch_match:
            inch = float(inch_match.group(1))
            return round(inch * 25.4)

        # Only accept naked numbers as mm when the field already implies a metric dimension.
        number = self._first_number(value_lower)
        return number

    def _parse_weight_kg(self, value: str):
        value_lower = value.lower().replace(",", ".")

        kg_match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", value_lower)
        if kg_match:
            return self._number_to_int_or_float(kg_match.group(1))

        lb_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lb|lbs|pounds)\b", value_lower)
        if lb_match:
            lb = float(lb_match.group(1))
            return round(lb * 0.453592)

        return self._first_number(value_lower)

    def _parse_fuel_liter(self, value: str):
        value_lower = value.lower().replace(",", ".")

        liter_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:l|ltr|litre|liter|litres|liters)\b", value_lower)
        if liter_match:
            return self._number_to_int_or_float(liter_match.group(1))

        gal_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:gal|gallon|gallons)\b", value_lower)
        if gal_match:
            gal = float(gal_match.group(1))
            return round(gal * 3.78541, 1)

        return self._first_number(value_lower)

    def _parse_cylinders(self, value: str):
        value_lower = value.lower()

        if "single cylinder" in value_lower or "single-cylinder" in value_lower:
            return 1

        if (
            "parallel twin" in value_lower
            or "inline twin" in value_lower
            or "twin cylinder" in value_lower
            or "twin-cylinder" in value_lower
        ):
            return 2

        match = re.search(r"(\d+)\s*[- ]?cylinder", value_lower)
        if match:
            return int(match.group(1))

        return None

    def _first_number(self, raw: str):
        if not raw:
            return None

        match = re.search(r"(\d+(?:[.,]\d+)?)", raw)
        if not match:
            return None

        return self._number_to_int_or_float(match.group(1))

    def _regex_value(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._normalize_text(match.group(1))

    def _number_to_int_or_float(self, raw):
        if raw is None:
            return None

        try:
            value = float(str(raw).replace(",", "."))
        except ValueError:
            return None

        return int(value) if value.is_integer() else value

    def _normalize_label(self, label: str) -> str:
        label = clean_text(label).lower()
        label = label.replace("&", "and")
        label = re.sub(r"[^a-z0-9\s]", " ", label)
        label = re.sub(r"\s+", " ", label).strip()
        return label

    def _normalize_text(self, text: str) -> str:
        text = text.replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s+", "\n", text)
        text = re.sub(r"\n+", "\n", text)
        return text.strip()

    def _append_source_value(self, data: dict, key: str, value: str):
        if not value:
            return

        current = data.get(key)
        if not current:
            data[key] = value
            return

        parts = [part.strip() for part in str(current).split(" | ")]
        if value not in parts:
            data[key] = f"{current} | {value}"

    def _absolute_url(self, href: str):
        if not href:
            return None
        return href if href.startswith("http") else urljoin(BASE, href)

    def _normalize_url(self, url: str):
        if not url:
            return None

        parsed = urlparse(url)
        path = re.sub(r"/+", "/", parsed.path)

        if "/motorcycles/" in path and not path.endswith("/"):
            path += "/"

        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _slug_from_url(self, url: str):
        if not url:
            return None

        parsed = urlparse(url)
        parts = [part for part in parsed.path.split("/") if part]

        if "motorcycles" not in parts:
            return None

        index = parts.index("motorcycles")
        if index + 1 >= len(parts):
            return None

        return parts[index + 1].lower()

    def _slugify(self, text: str):
        text = clean_text(text).lower()
        text = re.sub(r"[^a-z0-9]+", "-", text)
        return text.strip("-")

    def _detect_category(self, url: str, model_name: str | None = None) -> str:
        haystack = f"{url} {model_name or ''}".lower()

        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in haystack for kw in keywords):
                return category

        return "other"
