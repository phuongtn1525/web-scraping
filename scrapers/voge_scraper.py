from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import html
import re
import unicodedata

logger = get_logger(__name__)

BASE = "https://www.mforcevn.com"
DEFAULT_URL = "https://www.mforcevn.com/category/voge"
NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"

class VOGEScraper(BaseScraper):
    brand = "voge"
    base_url = BRAND_URLS.get("voge", DEFAULT_URL)

    PRODUCT_URLS = [
        "https://www.mforcevn.com/product-page/voge-ds900x",
    ]

    # Voge global pages may miss seat height, so use 1000PS as a model-level fallback.
    FALLBACK_SPEC_URLS = {
        "Voge DS900X": "https://www.1000ps.com/en-us/model/13062/voge-ds900x",
    }

    SPEC_FIELDS = (
        "displacement_cc",
        "cylinders",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    )

    SPEC_LABELS = {
        "cylinders": ["dong co", "engine type", "engine", "xi-lanh", "xy-lanh", "cylinder", "cylinders"],
        "displacement_cc": ["dung tich xi lanh", "dung tich xy lanh", "dung tich", "displacement"],
        "horsepower_hp": ["cong suat toi da", "cong suat cuc dai", "cong suat", "max power", "power"],
        "torque_nm": ["mo men xoan cuc dai", "mo men xoan toi da", "mo men xoan", "max torque", "torque"],
        "seat_height_mm": ["chieu cao yen", "seat height"],
        "weight_kg": ["trong luong", "curb weight", "kerb weight", "wet weight", "weight"],
        "tank_liter": ["dung tich binh xang", "dung tich nhien lieu", "fuel tank capacity", "fuel capacity"],
    }

    def scrape(self) -> list[dict]:
        records = []
        seen_urls = set()

        product_urls = self._get_product_urls()
        logger.info(f"[voge] Found {len(product_urls)} product URLs")

        for url in product_urls:
            if url in seen_urls:
                continue
            seen_urls.add(url)

            record = self.empty_record()
            record["brand"] = self.brand
            record["source_url"] = url
            record["availability"] = "available"

            detail_data = self._scrape_detail(url)
            record.update({k: v for k, v in detail_data.items() if v not in (None, "", [])})

            if not record.get("model_name"):
                record["model_name"] = self._model_name_from_url(url)

            record["model_name"] = self._normalize_model_name(record["model_name"])
            record["category"] = self._detect_category(record["model_name"], url)

            # Patch missing specs from fallback pages. For DS900X this mainly fixes seat_height_mm.
            fallback_data = self._scrape_fallback_specs(record["model_name"])
            for key, value in fallback_data.items():
                if value is not None and record.get(key) in (None, "", 0):
                    record[key] = value

            if not record.get("price_vnd"):
                record["price_vnd"] = "contact"

            missing = self._missing_spec_fields(record)
            if missing:
                logger.warning(
                    f"[voge] Missing specs for {record.get('model_name')}: {', '.join(missing)}"
                )

            logger.info(
                f"  → {record.get('model_name'):30s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('category')}"
            )

            records.append(record)

        logger.info(f"[voge] Total: {len(records)} models")
        return records

    def _get_product_urls(self):
        urls = []
        seen = set()

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
            for link in soup.select("a[href]"):
                href = link.get("href", "").strip()
                text = clean_text(link.get_text(" ", strip=True))
                target = self._strip_accents(f"{href} {text}".lower())
                if "/product-page/" not in href:
                    continue
                if not any(token in target for token in ["qjmotor", "qj motor", "qj-motor", "voge"]):
                    continue
                absolute = self._normalize_url(urljoin(BASE, href))
                if absolute not in seen:
                    urls.append(absolute)
                    seen.add(absolute)
        except Exception as e:
            logger.warning(f"[voge] Cannot fetch category page {self.base_url}: {e}")

        for url in self.PRODUCT_URLS:
            normalized = self._normalize_url(url)
            if normalized not in seen:
                urls.append(normalized)
                seen.add(normalized)

        return urls

    def _scrape_detail(self, url: str) -> dict:
        data = {}

        try:
            resp = self.get(url)
            html_text = resp.text or ""
            soup = make_soup(html_text)
        except Exception as e:
            logger.warning(f"[voge] Cannot fetch detail {url}: {e}")
            return data

        name = self._scrape_name(soup, url)
        if name:
            data["model_name"] = name

        price = self._scrape_price(soup, html_text)
        if price:
            data["price_vnd"] = price

        image_url = self._scrape_image_url(soup)
        if image_url:
            data["image_url"] = image_url

        specs = {}
        for parser_specs in (
            self._parse_specs_from_structured_text(soup.get_text("\n", strip=True)),
            self._parse_specs_from_raw_html(html_text),
        ):
            for key, value in parser_specs.items():
                if value is not None and specs.get(key) in (None, "", 0):
                    specs[key] = value

        for key, value in specs.items():
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value

        if specs:
            data["spec_source_type"] = "html"
            data["spec_source_url"] = url

        return data

    def _scrape_name(self, soup, url: str):
        for selector in ["h1", "meta[property='og:title']"]:
            el = soup.select_one(selector)
            if not el:
                continue
            text = el.get("content", "") if el.name == "meta" else el.get_text(" ", strip=True)
            text = self._normalize_model_name(text)
            if text:
                return text
        return self._model_name_from_url(url)

    def _scrape_price(self, soup, html_text: str = ""):
        visible_text = soup.get_text("\n", strip=True) if soup else ""
        html_text = html.unescape(html_text or "")

        texts = [
            self._truncate_before_related_products(visible_text),
            self._truncate_before_related_products(
                re.sub(r"<br\s*/?>", "\n", html_text, flags=re.I)
            ),
        ]

        for text in texts:
            text = (text or "").replace("\xa0", " ")
            text = self._normalize_text(text)

            direct = re.search(
                r"(\d{1,3}(?:[.\s]\d{3}){2,}\s*(?:₫|đ|vnd))\s*gia\b",
                self._strip_accents(text.lower()),
                flags=re.I,
            )
            if direct:
                price = self._parse_price_vnd(direct.group(1))
                if price:
                    return price

            prices = []
            for raw in re.findall(
                r"\d{1,3}(?:[.\s]\d{3}){2,}\s*(?:₫|đ|vnd)",
                text,
                flags=re.I,
            ):
                price = self._parse_price_vnd(raw)
                if price:
                    prices.append(price)

            if prices:
                return prices[-1]

        return None

    def _truncate_before_related_products(self, text: str):
        if not text:
            return ""

        markers = [
            "SẢN PHẨM LIÊN QUAN",
            "Sản phẩm liên quan",
            "SAN PHAM LIEN QUAN",
            "ĐIA CHỈ",
            "ĐỊA CHỈ",
            "HOTLINE",
        ]

        normalized = self._strip_accents(text.lower())
        cut_positions = []

        for marker in markers:
            marker_norm = self._strip_accents(marker.lower())
            pos = normalized.find(marker_norm)
            if pos != -1:
                cut_positions.append(pos)

        if not cut_positions:
            return text

        return text[: min(cut_positions)]

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one("meta[property='og:image']")
            or soup.select_one("img[src*='static.wixstatic.com']")
            or soup.select_one("img[src]")
        )
        if not img:
            return None
        src = img.get("content") or img.get("src") or img.get("data-src")
        return urljoin(BASE, src) if src else None

    def _parse_specs_from_structured_text(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text = self._normalize_text(text)
        lines = [self._clean_spec_line(line) for line in text.splitlines()]
        lines = [line for line in lines if line]

        for label, value in self._extract_label_value_pairs(lines):
            self._parse_spec_pair(label, value, specs)

        text_norm = self._normalize_spec_text(text)
        regex_specs = self._parse_specs_from_normalized_text(text_norm)
        for key, value in regex_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        return specs

    def _parse_specs_from_raw_html(self, html_text: str) -> dict:
        specs = {}
        if not html_text:
            return specs

        text = html.unescape(html_text)
        text = text.replace("\\u003C", "<").replace("\\u003E", ">").replace("\\u002F", "/").replace("\\/", "/")
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        text = re.sub(r"</(p|div|li|span|h\d)>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = self._normalize_text(text)

        text_specs = self._parse_specs_from_structured_text(text)
        for key, value in text_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        text_norm = self._normalize_spec_text(text)
        regex_specs = self._parse_specs_from_normalized_text(text_norm)
        for key, value in regex_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        return specs

    def _parse_specs_from_normalized_text(self, text_norm: str) -> dict:
        specs = {}
        if not text_norm:
            return specs

        patterns = [
            ("cylinders", r"(?:dong co|engine(?: type)?)[\s:：\-]*(.{0,160}?)(?=\n|duong kinh|dung tich|displacement|cong suat|max power|$)"),
            ("displacement_cc", r"(?:dung tich xi[\s\-]?lanh|dung tich xy[\s\-]?lanh|displacement)[\s:：\-]*(\d[\d.,]*)\s*(?:cc|cm3|cm\s*3)"),
            ("horsepower_hp", r"(?:cong suat toi da|cong suat cuc dai|cong suat|max power|power)[\s:：\-]*(.{0,120}?)(?=\n|mo[\s\-]?men|torque|$)"),
            ("torque_nm", r"(?:mo[\s\-]?men xoan cuc dai|mo[\s\-]?men xoan toi da|mo[\s\-]?men xoan|max torque|torque)[\s:：\-]*(.{0,100}?)(?=\n|he thong|fuel|$)"),
            ("seat_height_mm", r"(?:chieu cao yen|seat height)[\s:：\-]*(\d[\d.,]*)\s*mm"),
            ("weight_kg", r"(?:trong luong|curb weight|kerb weight|wet weight|weight)[\s:：\-]*(\d[\d.,]*)\s*kg"),
            ("tank_liter", r"(?:dung tich binh xang|dung tich nhien lieu|fuel tank capacity|fuel capacity)[\s:：\-]*(\d[\d.,]*)\s*(?:l|lit|liter|litre)\b"),
        ]

        for field, pattern in patterns:
            if specs.get(field):
                continue
            value = self._regex_value(text_norm, pattern)
            parsed = self._parse_field_value(field, value or "")
            if parsed is not None:
                specs[field] = parsed

        return specs

    def _extract_label_value_pairs(self, lines):
        pairs = []

        for i, line in enumerate(lines):
            label, value = self._split_label_value(line)
            if label and value:
                pairs.append((label, value))
                continue

            label_norm = self._normalize_label(line)
            if self._is_known_label(label_norm) and i + 1 < len(lines):
                value = lines[i + 1]
                if value and not self._is_heading(value):
                    pairs.append((line, value))

        return pairs

    def _split_label_value(self, line: str):
        line = self._clean_spec_line(line)
        if not line:
            return None, None

        for sep in [":", "："]:
            if sep in line:
                label, value = line.split(sep, 1)
                return clean_text(label), clean_text(value)

        match = re.match(
            r"^(Động cơ|Dung tích xi[\-\s]?lanh|Dung tích xy[\-\s]?lanh|Công suất tối đa|Công suất cực đại|Mô[\-\s]?men xoắn cực đại|Mô[\-\s]?men xoắn tối đa|Chiều cao yên|Trọng lượng|Dung tích bình xăng|Engine(?: Type)?|Displacement|Max\.?\s*Power|Power|Max\.?\s*Torque|Torque|Seat Height|Curb Weight|Fuel Tank Capacity|Fuel Capacity)\s+(.+)$",
            line,
            flags=re.I,
        )
        if match:
            return clean_text(match.group(1)), clean_text(match.group(2))

        return None, None

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)
        if not value_clean or self._is_empty_value(value_clean):
            return

        for field in (
            "tank_liter",
            "cylinders",
            "displacement_cc",
            "horsepower_hp",
            "torque_nm",
            "seat_height_mm",
            "weight_kg",
        ):
            if self._matches(label_norm, field):
                parsed = self._parse_field_value(field, value_clean)
                if parsed is not None:
                    specs[field] = parsed
                return

    def _parse_field_value(self, field: str, value: str):
        if field == "tank_liter":
            return self._parse_fuel_liter(value)
        if field == "cylinders":
            return self._parse_cylinders(value)
        if field == "displacement_cc":
            return self._parse_displacement_cc(value)
        if field == "horsepower_hp":
            return self._parse_power_hp(value)
        if field == "torque_nm":
            return self._parse_torque_nm(value)
        if field == "seat_height_mm":
            return self._parse_length_mm(value)
        if field == "weight_kg":
            return self._parse_weight_kg(value)
        return None

    def _matches(self, label_norm: str, field: str):
        return any(keyword in label_norm for keyword in self.SPEC_LABELS[field])

    def _is_known_label(self, label_norm: str):
        return any(self._matches(label_norm, field) for field in self.SPEC_LABELS)

    def _parse_price_vnd(self, raw: str):
        if not raw:
            return None
        if not re.search(r"(₫|đ|vnd)", raw, flags=re.I):
            return None
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None
        price = float(digits)
        return price if 50_000_000 <= price <= 5_000_000_000 else None

    def _parse_displacement_cc(self, value: str):
        value_norm = self._normalize_spec_text(value).replace("cm³", "cm3")
        match = re.search(rf"({NUM})\s*(?:cc|cm3|cm\s*3)\b", value_norm)
        if match:
            return self._to_number(match.group(1))
        if re.fullmatch(rf"{NUM}", value_norm.strip()):
            return self._to_number(value_norm.strip())
        return None

    def _parse_power_hp(self, value: str):
        value_norm = self._normalize_spec_text(value)

        # Vietnamese sites may use "mã lực" instead of HP:
        # "50.5 mã lực @ 10500 vòng/phút"
        hp_match = re.search(rf"({NUM})\s*(?:hp|bhp|ma\s*luc|mã\s*lực)\b", value_norm, flags=re.I)
        if hp_match:
            return self._to_number(hp_match.group(1))

        ps_match = re.search(rf"({NUM})\s*ps\b", value_norm)
        if ps_match:
            return self._to_number(ps_match.group(1))

        kw_match = re.search(rf"({NUM})\s*kw\b", value_norm)
        if kw_match:
            return round(float(self._to_number(kw_match.group(1))) * 1.34102, 1)

        return None

    def _parse_torque_nm(self, value: str):
        value_norm = self._normalize_spec_text(value)
        match = re.search(rf"({NUM})\s*(?:n\s*[.\-•]?\s*m|nm)\b", value_norm)
        if match:
            return self._to_number(match.group(1))
        return None

    def _parse_length_mm(self, value: str):
        value_norm = self._normalize_spec_text(value)
        match = re.search(rf"({NUM})\s*mm\b", value_norm)
        if match:
            return self._to_number(match.group(1))
        if re.fullmatch(rf"{NUM}", value_norm.strip()):
            return self._to_number(value_norm.strip())
        return None

    def _parse_weight_kg(self, value: str):
        value_norm = self._normalize_spec_text(value)
        match = re.search(rf"({NUM})\s*kg\b", value_norm)
        if match:
            return self._to_number(match.group(1))
        if re.fullmatch(rf"{NUM}", value_norm.strip()):
            return self._to_number(value_norm.strip())
        return None

    def _parse_fuel_liter(self, value: str):
        value_norm = self._normalize_spec_text(value)
        match = re.search(rf"({NUM})\s*(?:l|lit|liter|litre)\b", value_norm)
        if match:
            return self._to_number(match.group(1))
        if re.fullmatch(rf"{NUM}", value_norm.strip()):
            return self._to_number(value_norm.strip())
        return None

    def _parse_cylinders(self, value: str):
        value_norm = self._normalize_spec_text(value)

        if any(token in value_norm for token in [
            "2 xi lanh", "2 xi-lanh", "2 xy lanh", "2 xy-lanh",
            "hai xi-lanh", "2-cylinder", "two-cylinder",
            "parallel twin", "inline twin", "twin cylinder", "2 cylinder"
        ]):
            return 2

        if any(token in value_norm for token in [
            "1 xi lanh", "1 xi-lanh", "1 xy lanh", "1 xy-lanh",
            "mot xi lanh", "single cylinder", "single-cylinder"
        ]):
            return 1

        if any(token in value_norm for token in [
            "3 xi lanh", "3 xi-lanh", "3 xy lanh", "3 xy-lanh",
            "ba xi lanh", "three-cylinder", "3 cylinder"
        ]):
            return 3

        if any(token in value_norm for token in [
            "4 xi lanh", "4 xi-lanh", "4 xy lanh", "4 xy-lanh",
            "bon xi lanh", "four-cylinder", "inline-four", "4 cylinder"
        ]):
            return 4

        match = re.search(r"(\d+)\s*[- ]?(?:xi lanh|xy lanh|xilanh|cylinder|xi-lanh|xy-lanh)", value_norm)
        if match:
            return int(match.group(1))

        return None

    def _detect_category(self, model_name: str, url: str = ""):
        target = self._strip_accents(f"{model_name} {url}".lower())

        if "ds900" in target or "ds 900" in target:
            return "adventure"

        return "other"

    def _model_name_from_url(self, url: str):
        slug = urlparse(url).path.strip("/").split("/")[-1]
        return clean_text(slug.replace("-", " ").title())

    def _normalize_model_name(self, name: str):
        name = clean_text(name or "")
        name = re.sub(r"\s+", " ", name).strip()
        if not name:
            return name

        name_norm = self._strip_accents(name.lower())
        name_norm = name_norm.replace("-", " ")
        name_norm = re.sub(r"\s+", " ", name_norm).strip()

        if "ds900x" in name_norm or "ds 900x" in name_norm or "ds 900 x" in name_norm:
            return "Voge DS900X"

        name = re.sub(r"\bVoge\b", "Voge", name, flags=re.I)
        name = re.sub(r"\bDs\b", "DS", name, flags=re.I)
        name = re.sub(r"\bDS\s*900\s*X\b", "DS900X", name, flags=re.I)
        return name

    def _scrape_fallback_specs(self, model_name: str) -> dict:
        url = self.FALLBACK_SPEC_URLS.get(model_name)
        if not url:
            return {}

        data = {}

        try:
            resp = self.get(url)
            html_text = resp.text or ""
            soup = make_soup(html_text)
        except Exception as e:
            logger.warning(f"[voge] Cannot fetch fallback specs for {model_name}: {e}")
            return data

        text = soup.get_text("\n", strip=True)
        parsed = self._parse_1000ps_specs(text, html_text)

        for key, value in parsed.items():
            if value is not None:
                data[key] = value

        if data:
            data["spec_fallback_url"] = url
            data["spec_fallback_source_type"] = "1000ps_html"

        return data

    def _parse_1000ps_specs(self, visible_text: str, html_text: str = "") -> dict:
        specs = {}

        text = "\n".join([visible_text or "", html.unescape(html_text or "")])
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text_norm = self._normalize_spec_text(text)

        # 1000PS is used here mainly because seat height may be missing from official/global Voge pages.
        seat_patterns = [
            r"(?:seat height|saddle height|seat)\s*[:：]?\s*({num})\s*mm\b",
            r"({num})\s*mm\s*(?:seat height|saddle height)\b",
        ]
        for pattern in seat_patterns:
            match = re.search(pattern.format(num=NUM), text_norm, flags=re.I | re.S)
            if match:
                seat = self._parse_length_mm(match.group(1) + " mm")
                if seat:
                    specs["seat_height_mm"] = seat
                    break

        # Optional extras, in case 1000PS exposes them and MForce misses them.
        if not specs.get("weight_kg"):
            match = re.search(r"(?:weight|curb weight|kerb weight|wet weight)\s*[:：]?\s*({num})\s*kg\b".format(num=NUM), text_norm, flags=re.I | re.S)
            if match:
                specs["weight_kg"] = self._parse_weight_kg(match.group(1) + " kg")

        if not specs.get("tank_liter"):
            match = re.search(r"(?:fuel capacity|tank capacity|fuel tank)\s*[:：]?\s*({num})\s*(?:l|lit|liter|litre)\b".format(num=NUM), text_norm, flags=re.I | re.S)
            if match:
                specs["tank_liter"] = self._parse_fuel_liter(match.group(1) + " l")

        return specs


    def _missing_spec_fields(self, record: dict):
        return [field for field in self.SPEC_FIELDS if record.get(field) in (None, "")]

    def _is_empty_value(self, value: str):
        value_norm = self._normalize_spec_text(value).strip()
        return value_norm in {"n.a", "na", "n/a", "khong co thong tin", "khong co", ""}

    def _is_heading(self, text: str):
        text_norm = self._normalize_label(text)
        return text_norm in {"dong co", "ket cau", "kich thuoc trong luong", "kich thuoc and trong luong"}

    def _clean_spec_line(self, line: str):
        line = html.unescape(clean_text(line or ""))
        line = line.replace("\xa0", " ")
        line = line.lstrip("*•-– ").strip()
        return clean_text(line)

    def _normalize_label(self, label: str):
        label = clean_text(label or "").lower()
        label = self._strip_accents(label)
        label = label.replace("&", "and")
        label = re.sub(r"[-–—]", " ", label)
        label = re.sub(r"[^a-z0-9\s]", " ", label)
        return re.sub(r"\s+", " ", label).strip()

    def _normalize_text(self, text: str):
        text = html.unescape(text or "")
        text = text.replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s+", "\n", text)
        return re.sub(r"\n+", "\n", text).strip()

    def _normalize_spec_text(self, text: str):
        text = self._normalize_text(text).lower()
        text = self._strip_accents(text)
        text = text.replace("n.m", "nm").replace("n·m", "nm").replace("n-m", "nm")
        text = re.sub(r"[-–—]", "-", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _regex_value(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._normalize_text(match.group(1))

    def _to_number(self, token):
        if token is None:
            return None
        token = re.sub(r"[^0-9.,]", "", str(token).strip())
        if not token:
            return None

        if "," in token and "." in token:
            if token.rfind(",") > token.rfind("."):
                token = token.replace(".", "").replace(",", ".")
            else:
                token = token.replace(",", "")
        else:
            sep = "," if "," in token else ("." if "." in token else None)
            if sep:
                parts = token.split(sep)
                if len(parts) > 2:
                    token = token.replace(sep, "")
                elif len(parts[1]) == 3 and 1 <= len(parts[0]) <= 3:
                    token = token.replace(sep, "")
                else:
                    token = token.replace(",", ".")

        try:
            value = float(token)
        except ValueError:
            return None
        return int(value) if value.is_integer() else value

    def _strip_accents(self, text: str):
        text = unicodedata.normalize("NFD", text or "")
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        return text.replace("đ", "d").replace("Đ", "D")

    def _normalize_url(self, url: str):
        if not url:
            return None
        parsed = urlparse(url)
        path = re.sub(r"/+", "/", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
