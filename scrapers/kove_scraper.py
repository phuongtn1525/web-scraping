from urllib.parse import urljoin
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import html
import re
import unicodedata

logger = get_logger(__name__)

BASE = "https://hypmoto.com"
DEFAULT_URL = "https://hypmoto.com/kove-450-rally/"
NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"


class KoveScraper(BaseScraper):
    brand = "kove"

    # HYP Moto is a private importer/workshop source, not an official Vietnam distributor.
    base_url = BRAND_URLS.get("kove", DEFAULT_URL)

    PRODUCT_URLS = [
        "https://hypmoto.com/kove-450-rally/",
    ]

    SPEC_FIELDS = (
        "displacement_cc",
        "cylinders",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    )

    def scrape(self) -> list[dict]:
        records = []
        seen_urls = set()

        for url in self.PRODUCT_URLS:
            if url in seen_urls:
                continue
            seen_urls.add(url)

            record = self.empty_record()
            record["brand"] = self.brand
            record["source_url"] = url
            record["availability"] = "private_import"
            record["price_vnd"] = "contact"
            record["category"] = "adventure"

            detail_data = self._scrape_detail(url)
            record.update({k: v for k, v in detail_data.items() if v not in (None, "", [])})

            if not record.get("model_name"):
                record["model_name"] = "Kove 450 Rally"

            record["model_name"] = self._normalize_model_name(record["model_name"])

            missing = self._missing_spec_fields(record)
            if missing:
                logger.warning(
                    f"[kove] Missing specs for {record.get('model_name')}: {', '.join(missing)}"
                )

            logger.info(
                f"  → {record.get('model_name'):30s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('category')}"
            )

            records.append(record)

        logger.info(f"[kove] Total: {len(records)} models")
        return records

    def _scrape_detail(self, url: str) -> dict:
        data = {}

        try:
            resp = self.get(url)
            html_text = resp.text or ""
            soup = make_soup(html_text)
        except Exception as e:
            logger.warning(f"[kove] Cannot fetch detail {url}: {e}")
            return data

        name = self._scrape_name(soup)
        if name:
            data["model_name"] = name

        image_url = self._scrape_image_url(soup)
        if image_url:
            data["image_url"] = image_url

        text = soup.get_text("\n", strip=True)
        specs = self._parse_specs(text, html_text)

        for key, value in specs.items():
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value

        if specs:
            data["spec_source_type"] = "hypmoto_html"
            data["spec_source_url"] = url

        return data

    def _scrape_name(self, soup):
        for selector in ["h1", "meta[property='og:title']"]:
            el = soup.select_one(selector)
            if not el:
                continue

            text = el.get("content", "") if el.name == "meta" else el.get_text(" ", strip=True)
            text = self._normalize_model_name(text)

            if text:
                return text

        return None

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one("meta[property='og:image']")
            or soup.select_one("img[src]")
        )

        if not img:
            return None

        src = img.get("content") or img.get("src") or img.get("data-src")
        return urljoin(BASE, src) if src else None

    def _parse_specs(self, visible_text: str, html_text: str = "") -> dict:
        specs = {}

        text = "\n".join([visible_text or "", html.unescape(html_text or "")])
        text = text.replace("\\u003C", "<").replace("\\u003E", ">").replace("\\u002F", "/").replace("\\/", "/")
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        text = re.sub(r"</(p|div|li|span|h\d)>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = self._normalize_text(text)
        text_norm = self._normalize_spec_text(text)

        specs["cylinders"] = self._parse_cylinders(text_norm)

        specs["displacement_cc"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:displacement|dung tich xi lanh|dung tich xy lanh)[\s:：\-]*({num})\s*(?:cc|cm3|cm\s*3)\b",
                r"\b({num})\s*cc\b",
            ],
            parser=lambda value: self._parse_displacement_cc(value + " cc"),
        )

        specs["horsepower_hp"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:horsepower|cong suat|power)[^0-9]{{0,80}}({num})\s*(?:hp|bhp|ma\s*luc)\b",
                r"\b({num})\s*(?:hp|bhp|ma\s*luc)\b",
            ],
            parser=lambda value: self._parse_power_hp(value + " hp"),
        )

        specs["torque_nm"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:torque|mo men xoan)[^0-9]{{0,80}}({num})\s*(?:n\s*[.\-•]?\s*m|nm)\b",
                r"\b({num})\s*(?:n\s*[.\-•]?\s*m|nm)\b",
            ],
            parser=lambda value: self._parse_torque_nm(value + " nm"),
        )

        specs["seat_height_mm"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:seat height|chieu cao yen)[\s:：\-]*({num})\s*mm\b",
                r"\b({num})\s*mm\s*\((?:low seat|yen thap)",
            ],
            parser=lambda value: self._parse_length_mm(value + " mm"),
        )

        specs["weight_kg"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:dry weight|weight|trong luong)[\s:：\-]*({num})\s*kg\b",
                r"\b({num})\s*kg\b",
            ],
            parser=lambda value: self._parse_weight_kg(value + " kg"),
        )

        specs["tank_liter"] = self._first_number_for_patterns(
            text_norm,
            [
                r"(?:fuel capacity|tank capacity|dung tich binh xang|dung tich chua binh xang)[\s:：\-]*({num})\s*(?:l|lit|liter|litre)\b",
                r"\b({num})\s*l\b",
            ],
            parser=lambda value: self._parse_fuel_liter(value + " l"),
        )

        return {key: value for key, value in specs.items() if value is not None}

    def _first_number_for_patterns(self, text_norm: str, patterns: list[str], parser):
        for pattern in patterns:
            pattern = pattern.format(num=NUM)
            match = re.search(pattern, text_norm, flags=re.I | re.S)
            if match:
                parsed = parser(match.group(1))
                if parsed is not None:
                    return parsed
        return None

    def _parse_cylinders(self, value: str):
        value_norm = self._normalize_spec_text(value)

        if any(token in value_norm for token in [
            "xi-lanh don",
            "xi lanh don",
            "xy-lanh don",
            "xy lanh don",
            "single cylinder",
            "single-cylinder",
            "1 xi lanh",
            "1 xi-lanh",
            "1 cylinder",
        ]):
            return 1

        if any(token in value_norm for token in [
            "2 xi lanh",
            "2 xi-lanh",
            "2 xy lanh",
            "2 xy-lanh",
            "parallel twin",
            "twin cylinder",
            "2-cylinder",
            "2 cylinder",
        ]):
            return 2

        match = re.search(r"(\d+)\s*[- ]?(?:xi lanh|xy lanh|xilanh|cylinder|xi-lanh|xy-lanh)", value_norm)
        if match:
            return int(match.group(1))

        return None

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

        match = re.search(rf"({NUM})\s*(?:hp|bhp|ma\s*luc)\b", value_norm)
        if match:
            return self._to_number(match.group(1))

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

    def _normalize_model_name(self, name: str):
        name = clean_text(name or "")
        name = re.sub(r"\s+", " ", name).strip()

        if not name:
            return name

        name_norm = self._strip_accents(name.lower())
        if "kove" in name_norm and "450" in name_norm and "rally" in name_norm:
            return "Kove 450 Rally"

        return name

    def _missing_spec_fields(self, record: dict):
        return [field for field in self.SPEC_FIELDS if record.get(field) in (None, "")]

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
