from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import html
import re

logger = get_logger(__name__)

BASE = "https://www.mforcevn.com"
DEFAULT_URL = "https://www.mforcevn.com/category/benda"
NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"


class BendaScraper(BaseScraper):
    brand = "benda"
    base_url = BRAND_URLS.get("benda", DEFAULT_URL)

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
        "cruiser": ["napoleon", "chinchilla", "bobber", "cruiser"],
        "retro": ["retro", "classic"],
        "naked": ["naked"],
        "sport": ["sport"],
        "adventure": ["adventure", "adv"],
    }

    PRODUCT_SEEDS = [
        "https://www.mforcevn.com/product-page/benda-napoleon-250",
    ]

    # (page, spec-block code). Every bendamoto.com product page embeds the spec arrays of ALL
    # models as `{ type: '<code>', data: [...] }`; only the block for this model may be read.
    GLOBAL_SPEC_FALLBACKS = {
        "benda chinchilla 500": ("https://bendamoto.com/product/chinchilla-500/", "ccl500"),
        "benda napoleon 500": ("https://bendamoto.com/product/napoleon-500/", "npl500"),
        "benda napoleon 250": ("https://bendamoto.com/product/napoleonbob-250/", "npl250"),
    }

    USE_PDF_MANUAL_FALLBACK = False

    def scrape(self) -> list[dict]:
        data = []
        seen_urls = set()
        queue = []

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
            queue.extend(self._extract_benda_product_urls(soup))
        except Exception as e:
            logger.error(f"[benda] Cannot fetch listing: {e}")

        for url in self.PRODUCT_SEEDS:
            normalized = self._normalize_url(url)
            if normalized not in queue:
                queue.append(normalized)

        idx = 0
        while idx < len(queue):
            detail_url = queue[idx]
            idx += 1

            if detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            record, related_urls = self._scrape_detail(detail_url)

            for related_url in related_urls:
                if related_url not in seen_urls and related_url not in queue:
                    queue.append(related_url)

            if not record:
                continue

            if self._normalize_brand_key(record.get("model_name")) != "benda":
                continue

            if not record.get("price_vnd"):
                record["price_vnd"] = "contact"

            missing = self._missing_spec_fields(record)
            if missing:
                logger.warning(f"[benda] Missing specs for {record.get('model_name')}: {', '.join(missing)}")

            logger.info(
                f"  → {record.get('model_name'):28s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('category')}"
            )
            data.append(record)

        logger.info(f"[benda] Total: {len(data)} models")
        return data

    def _scrape_detail(self, url: str):
        record = self.empty_record()
        related_urls = []

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[benda] Cannot fetch detail {url}: {e}")
            return None, related_urls

        name = self._scrape_name(soup, url)
        if not name:
            return None, related_urls

        record["model_name"] = name
        record["source_url"] = url
        record["availability"] = "available"
        record["category"] = self._detect_category(name, url)

        price = self._scrape_price(soup)
        if price:
            record["price_vnd"] = price

        image_url = self._scrape_image_url(soup)
        if image_url:
            record["image_url"] = image_url

        specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))
        for key, value in specs.items():
            if value is not None and record.get(key) in (None, "", 0):
                record[key] = value

        if specs:
            record["spec_source_type"] = "html"
            record["spec_source_url"] = url

        if self._missing_spec_fields(record):
            # bendamoto.com is Benda's official global site
            fallback_data = self._scrape_global_fallback(record.get("model_name"))
            for key, value in fallback_data.items():
                if key.startswith("spec_fallback_"):
                    record[key] = value
            self.fill_missing(
                record,
                {k: v for k, v in fallback_data.items() if not k.startswith("spec_fallback_")},
                "oem_foreign",
                fallback_data.get("spec_fallback_url"),
            )

        related_urls = self._extract_benda_product_urls(soup)
        return record, related_urls

    def _scrape_global_fallback(self, model_name: str) -> dict:
        key = self._model_key(model_name)
        entry = self.GLOBAL_SPEC_FALLBACKS.get(key)
        if not entry:
            return {}
        url, code = entry

        try:
            html_text = self.get(url).text or ""
        except Exception as e:
            logger.warning(f"[benda] Cannot fetch global fallback {url}: {e}")
            return {}

        # Page-wide parsers (text/FAQ/all params) mix in other models' specs, so read only
        # this model's block. No block -> no fallback values.
        data = {}
        for label, value in self._spec_block_pairs(html_text, code):
            self._parse_spec_pair(label, value, data)

        if not data:
            logger.warning(f"[benda] No '{code}' spec block on {url}")
            return {}

        data["spec_fallback_url"] = url
        data["spec_fallback_market"] = "global"
        data["spec_fallback_source_type"] = "html"
        return data

    def _spec_block_pairs(self, html_text: str, code: str) -> list[tuple[str, str]]:
        for m in re.finditer(r"type:\s*'%s',\s*data:\s*\[" % re.escape(code), html_text):
            nxt = re.search(r"\n\s*\{\s*\n?\s*type:\s*'", html_text[m.end():])
            block = html_text[m.end(): m.end() + (nxt.start() if nxt else 6000)]
            pairs = re.findall(r"label:\s*'([^']+)',\s*value:\s*'([^']*)'", block)
            if pairs:
                return pairs
        return []

    def _parse_params_group_specs(self, soup) -> dict:
        specs = {}

        for item in soup.select(".params_group_data_box"):
            label_el = item.select_one(".params_group_data_label")
            value_el = item.select_one(".params_group_data_value")
            if not label_el or not value_el:
                continue

            label = clean_text(label_el.get_text(" ", strip=True))
            value = clean_text(value_el.get_text(" ", strip=True))
            if not label or not value:
                continue

            self._parse_spec_pair(label, value, specs)

        return specs

    def _parse_params_group_specs_from_html(self, html_text: str) -> dict:
        specs = {}
        if not html_text:
            return specs

        text = html.unescape(html_text)
        text = text.replace("\\u003C", "<").replace("\\u003E", ">")
        text = text.replace('\\\"', '"').replace('\\/', '/')

        patterns = [
            re.compile(
                r'class=["\'][^"\']*params_group_data_label[^"\']*["\'][^>]*>(?P<label>.*?)</span>.*?class=["\'][^"\']*params_group_data_value[^"\']*["\'][^>]*>(?P<value>.*?)</span>',
                flags=re.S | re.I,
            ),
            re.compile(
                r'params_group_data_label[^>]*>(?P<label>.*?)</span>.*?params_group_data_value[^>]*>(?P<value>.*?)</span>',
                flags=re.S | re.I,
            ),
        ]

        for pattern in patterns:
            for match in pattern.finditer(text):
                label = self._clean_html_fragment(match.group("label"))
                value = self._clean_html_fragment(match.group("value"))
                if label and value:
                    self._parse_spec_pair(label, value, specs)

        json_pair_patterns = [
            re.compile(
                r'"(?:label|name|title)"\\s*:\\s*"(?P<label>[^"{}]{2,80})".{0,240}?"(?:value|val|text)"\\s*:\\s*"(?P<value>[^"{}]{1,80})"',
                flags=re.S | re.I,
            ),
            re.compile(
                r'"params_group_data_label"\\s*:\\s*"(?P<label>[^"{}]{2,80})".{0,240}?"params_group_data_value"\\s*:\\s*"(?P<value>[^"{}]{1,80})"',
                flags=re.S | re.I,
            ),
        ]

        for pattern in json_pair_patterns:
            for match in pattern.finditer(text):
                label = self._clean_html_fragment(match.group("label"))
                value = self._clean_html_fragment(match.group("value"))
                if label and value:
                    self._parse_spec_pair(label, value, specs)

        compact_specs = self._parse_compact_global_specs(text)
        for field, value in compact_specs.items():
            if value is not None and specs.get(field) in (None, "", 0):
                specs[field] = value

        return specs

    def _parse_compact_global_specs(self, html_text: str) -> dict:
        specs = {}
        text = html.unescape(html_text or "")
        text = re.sub(r"<[^>]+>", " ", text)
        text = self._strip_accents(self._normalize_text(text).lower())

        patterns = {
            "seat_height_mm": r"seat\s*height[^0-9]{0,80}(\d{2,4}(?:[.,]\d+)?)\s*mm",
            "torque_nm": r"(?:max\.?\s*torque|maximum\s*torque|torque)[^0-9]{0,80}(\d+(?:[.,]\d+)?)\s*(?:n\s*[.·•\-]?\s*m|nm)",
            "tank_liter": r"fuel\s*tank\s*capacity[^0-9]{0,80}(\d+(?:[.,]\d+)?)\s*l",
            "weight_kg": r"(?:curb\s*weight|kerb\s*weight|wet\s*weight)[^0-9]{0,80}(\d{2,4}(?:[.,]\d+)?)\s*kg",
            "displacement_cc": r"displacement[^0-9]{0,80}(\d{2,5}(?:[.,]\d+)?)\s*cc",
            "horsepower_hp": r"(?:max\.?\s*power|maximum\s*power|power)[^0-9]{0,80}(\d+(?:[.,]\d+)?)\s*kw",
        }

        for field, pattern in patterns.items():
            match = re.search(pattern, text, flags=re.S | re.I)
            if not match:
                continue
            raw = match.group(1)
            if field == "seat_height_mm":
                specs[field] = self._parse_length_mm(raw + " mm")
            elif field == "torque_nm":
                specs[field] = self._parse_torque_nm(raw + " Nm")
            elif field == "tank_liter":
                specs[field] = self._parse_fuel_liter(raw + " l")
            elif field == "weight_kg":
                specs[field] = self._parse_weight_kg(raw + " kg")
            elif field == "displacement_cc":
                specs[field] = self._parse_displacement_cc(raw + " cc")
            elif field == "horsepower_hp":
                specs[field] = self._parse_power_hp(raw + " kw")

        if not specs.get("cylinders") and re.search(r"(?:engine\s*type|engine)[^\n]{0,120}\bv\s*2\b|\bv2\b|v[-\s]?twin", text):
            specs["cylinders"] = 2

        return specs

    def _clean_html_fragment(self, raw: str):
        if raw is None:
            return ""
        text = html.unescape(str(raw))
        text = text.replace("\\n", " ").replace("\\t", " ")
        text = re.sub(r"<[^>]+>", " ", text)
        return clean_text(text)

    def _missing_fields_from_specs(self, specs: dict):
        return [field for field in self.SPEC_FIELDS if specs.get(field) in (None, "")]

    def _scrape_manual_pdf_specs(self, soup, page_url: str) -> dict:
        specs = {}
        for pdf_url in self._extract_manual_pdf_urls(soup, page_url):
            pdf_text = self._fetch_pdf_text(pdf_url)
            if not pdf_text:
                continue

            pdf_specs = self._parse_manual_pdf_specs(pdf_text)
            for field, value in pdf_specs.items():
                if value is not None and specs.get(field) in (None, "", 0):
                    specs[field] = value

        return specs

    def _extract_manual_pdf_urls(self, soup, page_url: str):
        urls = []
        seen = set()

        for link in soup.select("a[href]"):
            href = link.get("href", "").strip()
            text = clean_text(link.get_text(" ", strip=True)).lower()
            if not href:
                continue

            target = f"{href} {text}".lower()
            if ".pdf" not in target and "manual" not in target:
                continue

            url = href if href.startswith("http") else urljoin(page_url, href)
            url = self._normalize_url(url)
            if url and url not in seen:
                urls.append(url)
                seen.add(url)

        return urls

    def _fetch_pdf_text(self, url: str):
        try:
            resp = self.get(url)
            content = getattr(resp, "content", None)
            if not content:
                content = getattr(resp, "text", "").encode("utf-8", errors="ignore")
        except Exception as e:
            logger.warning(f"[benda] Cannot fetch manual PDF {url}: {e}")
            return None

        try:
            from io import BytesIO
            try:
                from pypdf import PdfReader
            except ModuleNotFoundError:
                from PyPDF2 import PdfReader

            reader = PdfReader(BytesIO(content))
            pages = []
            for page in reader.pages:
                try:
                    pages.append(page.extract_text() or "")
                except Exception:
                    continue
            return "\n".join(pages)
        except ModuleNotFoundError:
            logger.warning("[benda] PDF fallback skipped: install pypdf or PyPDF2 to parse manual PDFs")
        except Exception as e:
            logger.warning(f"[benda] Cannot parse manual PDF {url}: {e}")

        return None

    def _parse_manual_pdf_specs(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text_norm = self._strip_accents(self._normalize_text(text).lower())

        patterns = {
            "displacement_cc": [
                r"actual displacement\s+(\d{2,5}(?:[.,]\d+)?)\s*(?:ml|cc|cm3)",
                r"displacement\s+(\d{2,5}(?:[.,]\d+)?)\s*(?:ml|cc|cm3)",
            ],
            "horsepower_hp": [
                r"maximum net power\s+(\d+(?:[.,]\d+)?)\s*kw",
                r"maximum power\s+(\d+(?:[.,]\d+)?)\s*kw",
                r"maximum net power\s+(\d+(?:[.,]\d+)?)\s*(?:hp|ps|bhp)",
            ],
            "torque_nm": [
                r"maximum torque\s+(\d+(?:[.,]\d+)?)\s*(?:n\s*[.·•\-]?\s*m|nm)",
            ],
            "weight_kg": [
                r"vehicle curb weight\s+(\d{2,4}(?:[.,]\d+)?)\s*kg",
                r"curb weight\s+(\d{2,4}(?:[.,]\d+)?)\s*kg",
            ],
            "tank_liter": [
                r"fuel tank capacity\s+(\d+(?:[.,]\d+)?)\s*l",
            ],
            "seat_height_mm": [
                r"seat height\s+(\d{2,4}(?:[.,]\d+)?)\s*mm",
                r"(\d{2,4}(?:[.,]\d+)?)\s*mm\s*seat height",
            ],
        }

        for field, field_patterns in patterns.items():
            if specs.get(field):
                continue
            for pattern in field_patterns:
                match = re.search(pattern, text_norm, flags=re.S)
                if not match:
                    continue
                raw = match.group(1)
                if field == "displacement_cc":
                    specs[field] = self._parse_displacement_cc(raw + " cc")
                elif field == "horsepower_hp":
                    unit = "kw" if "kw" in pattern else "hp"
                    specs[field] = self._parse_power_hp(raw + " " + unit)
                elif field == "torque_nm":
                    specs[field] = self._parse_torque_nm(raw + " Nm")
                elif field == "weight_kg":
                    specs[field] = self._parse_weight_kg(raw + " kg")
                elif field == "tank_liter":
                    specs[field] = self._parse_fuel_liter(raw + " l")
                elif field == "seat_height_mm":
                    specs[field] = self._parse_length_mm(raw + " mm")
                break

        if not specs.get("cylinders") and re.search(r"engine form\s+v[-\s]?two cylinder|engine form\s+v[-\s]?shaped twin cylinder|v[-\s]?twin", text_norm):
            specs["cylinders"] = 2

        return specs

    def _parse_global_faq_specs(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text_norm = self._strip_accents(self._normalize_text(text).lower())

        if not specs.get("displacement_cc"):
            match = re.search(r"(\d{2,5}(?:[.,]\d+)?)\s*cc[^\n]{0,80}(?:v[-\s]?twin|engine)", text_norm, flags=re.S)
            if match:
                specs["displacement_cc"] = self._parse_displacement_cc(match.group(1) + " cc")

        if not specs.get("cylinders") and re.search(r"v[-\s]?twin|v twin", text_norm):
            specs["cylinders"] = 2

        if not specs.get("horsepower_hp"):
            match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:horsepower|hp)\b", text_norm)
            if match:
                specs["horsepower_hp"] = self._parse_power_hp(match.group(1) + " hp")

        if not specs.get("torque_nm"):
            match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:lb[-\s]?ft|ft[-\s]?lb|pound[-\s]?feet)[^\n]{0,40}torque", text_norm)
            if match:
                lbft = self._number_to_int_or_float(match.group(1))
                if lbft:
                    specs["torque_nm"] = round(float(lbft) * 1.3558179483, 1)

        if not specs.get("torque_nm"):
            match = re.search(r"torque[^\n]{0,80}(\d+(?:[.,]\d+)?)\s*(?:lb[-\s]?ft|ft[-\s]?lb|pound[-\s]?feet)", text_norm)
            if match:
                lbft = self._number_to_int_or_float(match.group(1))
                if lbft:
                    specs["torque_nm"] = round(float(lbft) * 1.3558179483, 1)

        if not specs.get("seat_height_mm"):
            match = re.search(r"(\d{2,4}(?:[.,]\d+)?)\s*mm\s*seat height", text_norm)
            if match:
                specs["seat_height_mm"] = self._parse_length_mm(match.group(1) + " mm")

        if not specs.get("seat_height_mm"):
            match = re.search(r"seat height[^\n]{0,80}(\d{2,4}(?:[.,]\d+)?)\s*mm", text_norm)
            if match:
                specs["seat_height_mm"] = self._parse_length_mm(match.group(1) + " mm")

        if not specs.get("tank_liter"):
            match = re.search(r"full\s+(\d+(?:[.,]\d+)?)\s*[-\s]?liter[^\n]{0,40}tank", text_norm)
            if match:
                specs["tank_liter"] = self._parse_fuel_liter(match.group(1) + " l")

        if not specs.get("tank_liter"):
            match = re.search(r"(\d+(?:[.,]\d+)?)\s*[-\s]?liter[^\n]{0,40}tank", text_norm)
            if match:
                specs["tank_liter"] = self._parse_fuel_liter(match.group(1) + " l")

        return specs

    def _extract_benda_product_urls(self, soup):
        urls = []
        seen = set()

        for link in soup.select("a[href*='/product-page/']"):
            href = link.get("href", "").strip()
            if not href:
                continue

            text = clean_text(link.get_text(" ", strip=True))
            img = link.select_one("img[alt]")
            alt = clean_text(img.get("alt", "")) if img else ""
            url = self._normalize_url(self._absolute_url(href))
            slug = self._slug_from_url(url)
            target = self._strip_accents(f"{text} {alt} {slug}".lower())

            if not self._looks_like_benda(target):
                continue

            if url not in seen:
                urls.append(url)
                seen.add(url)

        return urls

    def _scrape_name(self, soup, url: str):
        for selector in ["h1", "[data-hook='product-title']", ".product-title"]:
            el = soup.select_one(selector)
            if el:
                text = clean_text(el.get_text(" ", strip=True))
                if text:
                    return self._normalize_model_name(text)

        slug = self._slug_from_url(url)
        return self._normalize_model_name(slug.replace("-", " ").title())

    def _scrape_price(self, soup):
        text = soup.get_text("\n", strip=True)
        text = text.split("SẢN PHẨM LIÊN QUAN")[0]
        text = text.split("Sản phẩm liên quan")[0]
        prices = []

        for raw in re.findall(r"\d{1,3}(?:[.,]\d{3}){2,}\s*(?:₫|đ|vnd)", text, flags=re.I):
            price = self._parse_price_vnd(raw)
            if price:
                prices.append(price)

        return prices[-1] if prices else None

    def _parse_specs_from_text(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text = self._normalize_text(text)
        lines = [clean_text(line) for line in text.splitlines() if clean_text(line)]

        for label, value in self._extract_label_value_pairs(lines):
            self._parse_spec_pair(label, value, specs)

        text_norm = self._strip_accents(text.lower())

        if not specs.get("displacement_cc"):
            value = self._regex_value(text_norm, r"(?:dung tich x[yi][-\s]?lanh|displacement)[^0-9]{0,40}([\d.,]+)\s*cc")
            parsed = self._parse_displacement_cc(value or "")
            if parsed:
                specs["displacement_cc"] = parsed

        if not specs.get("horsepower_hp"):
            value = self._regex_value(text_norm, r"(?:cong suat toi da|cong suat cuc dai|power|max power)[^0-9]{0,40}(.+?)(?=\n|$)")
            parsed = self._parse_power_hp(value or "")
            if parsed:
                specs["horsepower_hp"] = parsed

        if not specs.get("torque_nm"):
            value = self._regex_value(text_norm, r"(?:mo-men xoan cuc dai|mo men xoan cuc dai|torque|max torque)[^0-9]{0,40}(.+?)(?=\n|$)")
            parsed = self._parse_torque_nm(value or "")
            if parsed:
                specs["torque_nm"] = parsed

        if not specs.get("seat_height_mm"):
            value = self._regex_value(text_norm, r"(?:chieu cao yen|seat height)[^0-9]{0,40}([\d.,]+)\s*mm")
            parsed = self._parse_length_mm(value or "")
            if parsed:
                specs["seat_height_mm"] = parsed

        if not specs.get("weight_kg"):
            value = self._regex_value(text_norm, r"(?:trong luong uot|trong luong|weight)[^0-9]{0,40}([\d.,]+)\s*kg")
            parsed = self._parse_weight_kg(value or "")
            if parsed:
                specs["weight_kg"] = parsed

        if not specs.get("tank_liter"):
            value = self._regex_value(text_norm, r"(?:dung tich binh xang|fuel capacity|fuel tank capacity)[^0-9]{0,40}([\d.,]+)\s*(?:l|lit|liter|litre)")
            parsed = self._parse_fuel_liter(value or "")
            if parsed:
                specs["tank_liter"] = parsed

        if not specs.get("cylinders"):
            cylinders = self._parse_cylinders(text_norm)
            if cylinders:
                specs["cylinders"] = cylinders

        return specs

    def _extract_label_value_pairs(self, lines):
        pairs = []

        for line in lines:
            match = re.match(r"([^:：]{2,90})\s*[:：]\s*(.+)$", line)
            if not match:
                continue

            label = clean_text(match.group(1))
            value = clean_text(match.group(2))
            if label and value:
                pairs.append((label, value))

        return pairs

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)

        if not label_norm or not value_clean:
            return

        if any(token in label_norm for token in ["dong co", "loai dong co", "engine"]):
            cylinders = self._parse_cylinders(value_clean)
            if cylinders:
                specs["cylinders"] = cylinders

        if any(token in label_norm for token in ["dung tich xi lanh", "dung tich xy lanh", "displacement"]):
            parsed = self._parse_displacement_cc(value_clean)
            if parsed:
                specs["displacement_cc"] = parsed
            return

        if any(token in label_norm for token in ["cong suat toi da", "cong suat cuc dai", "power"]):
            parsed = self._parse_power_hp(value_clean)
            if parsed:
                specs["horsepower_hp"] = parsed
            return

        if any(token in label_norm for token in ["mo men xoan cuc dai", "mo-men xoan cuc dai", "torque", "max. torque", "max torque"]):
            parsed = self._parse_torque_nm(value_clean)
            if parsed:
                specs["torque_nm"] = parsed
            return

        if any(token in label_norm for token in ["chieu cao yen", "seat height"]):
            parsed = self._parse_length_mm(value_clean)
            if parsed:
                specs["seat_height_mm"] = parsed
            return

        if any(token in label_norm for token in ["trong luong uot", "trong luong", "weight"]):
            parsed = self._parse_weight_kg(value_clean)
            if parsed:
                specs["weight_kg"] = parsed
            return

        if any(token in label_norm for token in ["dung tich binh xang", "fuel capacity", "fuel tank capacity"]):
            parsed = self._parse_fuel_liter(value_clean)
            if parsed:
                specs["tank_liter"] = parsed
            return

    def _parse_price_vnd(self, raw: str):
        if not raw:
            return None

        if not re.search(r"(₫|đ|vnd)", raw, flags=re.I):
            return None

        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None

        price = float(digits)
        return price if 10_000_000 <= price <= 5_000_000_000 else None

    def _parse_displacement_cc(self, value: str):
        value_norm = self._strip_accents(value.lower()).replace(",", ".")
        match = re.search(r"(\d{2,5}(?:\.\d+)?)\s*(?:cc|cm3|cm\s*3)", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))
        if re.fullmatch(r"\d{2,5}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())
        return None

    def _parse_power_hp(self, value: str):
        value_norm = self._strip_accents(value.lower()).replace(",", ".")

        hp = re.search(r"(\d+(?:\.\d+)?)\s*(?:hp|ps|bhp|ma luc)", value_norm)
        if hp:
            return self._number_to_int_or_float(hp.group(1))

        kw = re.search(r"(\d+(?:\.\d+)?)\s*kw", value_norm)
        if kw:
            return round(float(kw.group(1)) * 1.34102, 1)

        return None

    def _parse_torque_nm(self, value: str):
        value_norm = self._strip_accents(value.lower()).replace(",", ".")
        if "khong co thong tin" in value_norm or "n.a" in value_norm:
            return None

        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:n\s*[.·•\-]?\s*m|nm)", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        return None

    def _parse_length_mm(self, value: str):
        value_norm = value.lower().replace(",", ".")
        if "n.a" in value_norm or "khong co thong tin" in self._strip_accents(value_norm):
            return None

        match = re.search(r"(\d{2,4}(?:\.\d+)?)\s*mm", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        if re.fullmatch(r"\d{2,4}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _parse_weight_kg(self, value: str):
        value_norm = value.lower().replace(",", ".")
        match = re.search(r"(\d{2,4}(?:\.\d+)?)\s*kg", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))
        if re.fullmatch(r"\d{2,4}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())
        return None

    def _parse_fuel_liter(self, value: str):
        value_norm = value.lower().replace(",", ".")
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:l|lit|liter|litre)", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))
        if re.fullmatch(r"\d+(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())
        return None

    def _parse_cylinders(self, value: str):
        value_norm = self._strip_accents(value.lower())

        direct = re.search(r"(\d+)\s*(?:x[yi][-\s]?lanh|xi[-\s]?lanh|xy[-\s]?lanh|cylinder)", value_norm)
        if direct:
            return int(direct.group(1))

        if any(token in value_norm for token in ["v2", "v-2", "v twin", "v-twin", "2 xi lanh", "hai xi lanh", "twin"]):
            return 2

        if any(token in value_norm for token in ["1 xi lanh", "mot xi lanh", "single cylinder", "single-cylinder"]):
            return 1

        if any(token in value_norm for token in ["4 xi lanh", "bon xi lanh", "inline four", "four cylinder"]):
            return 4

        return None

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one("meta[property='og:image']")
            or soup.select_one("img[src*='static.wixstatic.com']")
            or soup.select_one("img[src]")
        )
        if not img:
            return None
        src = img.get("content") or img.get("src") or img.get("data-src")
        return self._absolute_url(src) if src else None

    def _detect_category(self, model_name: str, url: str = ""):
        target = self._strip_accents(f"{model_name or ''} {url or ''}".lower())
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(keyword in target for keyword in keywords):
                return category
        return "other"

    def _looks_like_benda(self, target: str):
        return any(token in target for token in ["benda", "napoleon", "chinchilla"])

    def _normalize_brand_key(self, model_name: str):
        key = self._strip_accents((model_name or "").lower())
        return "benda" if self._looks_like_benda(key) else "other"

    def _model_key(self, text: str):
        text = self._normalize_model_name(text or "")
        text = self._strip_accents(text.lower())
        return re.sub(r"[^a-z0-9]+", " ", text).strip()

    def _normalize_model_name(self, name: str):
        name = html.unescape(clean_text(name or ""))
        name = name.replace("™", "").replace("®", "")
        name = re.sub(r"\s+", " ", name).strip()

        replacements = {
            "Benda Napoleon500": "Benda Napoleon 500",
            "Napoleon500": "Benda Napoleon 500",
            "Napoleon 500": "Benda Napoleon 500",
            "Napoleonbob 500": "Benda Napoleon 500",
            "Benda Napoleonbob 500": "Benda Napoleon 500",
            "Benda Napoleon250": "Benda Napoleon 250",
            "Napoleon250": "Benda Napoleon 250",
            "Napoleon 250": "Benda Napoleon 250",
            "Napoleonbob 250": "Benda Napoleon 250",
            "Benda Napoleonbob 250": "Benda Napoleon 250",
            "Benda Chinchilla500": "Benda Chinchilla 500",
            "Chinchilla 500": "Benda Chinchilla 500",
        }
        return replacements.get(name, name)

    def _missing_spec_fields(self, record: dict):
        return [field for field in self.SPEC_FIELDS if record.get(field) in (None, "")]

    def _number_to_int_or_float(self, raw):
        if raw is None:
            return None

        text = str(raw).strip().replace(",", ".")
        if re.fullmatch(r"\d{1,3}\.\d{3}", text):
            text = text.replace(".", "")

        try:
            value = float(text)
        except ValueError:
            return None

        return int(value) if value.is_integer() else value

    def _normalize_label(self, label: str):
        label = clean_text(label or "").lower()
        label = self._strip_accents(label)
        label = label.replace("&", "and")
        label = re.sub(r"[^a-z0-9\s-]", " ", label)
        return re.sub(r"\s+", " ", label).strip()

    def _normalize_text(self, text: str):
        text = (text or "").replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s+", "\n", text)
        return re.sub(r"\n+", "\n", text).strip()

    def _regex_value(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._normalize_text(match.group(1))

    def _absolute_url(self, href: str):
        if not href:
            return None
        if href.startswith("//"):
            return "https:" + href
        return href if href.startswith("http") else urljoin(BASE, href)

    def _normalize_url(self, url: str):
        if not url:
            return None
        parsed = urlparse(url)
        path = re.sub(r"/+", "/", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _slug_from_url(self, url: str):
        return urlparse(url or "").path.strip("/").split("/")[-1].lower()

    def _strip_accents(self, text: str):
        replacements = {
            "à": "a", "á": "a", "ả": "a", "ã": "a", "ạ": "a",
            "ă": "a", "ằ": "a", "ắ": "a", "ẳ": "a", "ẵ": "a", "ặ": "a",
            "â": "a", "ầ": "a", "ấ": "a", "ẩ": "a", "ẫ": "a", "ậ": "a",
            "è": "e", "é": "e", "ẻ": "e", "ẽ": "e", "ẹ": "e",
            "ê": "e", "ề": "e", "ế": "e", "ể": "e", "ễ": "e", "ệ": "e",
            "ì": "i", "í": "i", "ỉ": "i", "ĩ": "i", "ị": "i",
            "ò": "o", "ó": "o", "ỏ": "o", "õ": "o", "ọ": "o",
            "ô": "o", "ồ": "o", "ố": "o", "ổ": "o", "ỗ": "o", "ộ": "o",
            "ơ": "o", "ờ": "o", "ớ": "o", "ở": "o", "ỡ": "o", "ợ": "o",
            "ù": "u", "ú": "u", "ủ": "u", "ũ": "u", "ụ": "u",
            "ư": "u", "ừ": "u", "ứ": "u", "ử": "u", "ữ": "u", "ự": "u",
            "ỳ": "y", "ý": "y", "ỷ": "y", "ỹ": "y", "ỵ": "y",
            "đ": "d",
        }

        for src, dst in replacements.items():
            text = text.replace(src, dst).replace(src.upper(), dst.upper())

        return text
