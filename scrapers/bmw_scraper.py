from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)

NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"

BASE = "https://www.bmw-motorcycles.vn"
DEFAULT_URL = "https://www.bmw-motorcycles.vn/vi/models/modeloverview.html"

class BMWScraper(BaseScraper):
    brand = "bmw"
    base_url = BRAND_URLS.get("bmw", DEFAULT_URL)

    SPEC_FIELDS = (
        "displacement_cc",
        "cylinders",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    )

    EXCLUDE_KEYWORDS = [
        "c 400 gt",
        "urban_mobility",
        "urban mobility",
        "scooter",
    ]

    EXCLUDE_MODEL_SLUGS = {
        "rninet",
    }

    MODEL_LINK_RE = re.compile(r"/vi/models/.+\.html$", re.I)

    MODEL_NAME_OVERRIDES = {
        "m1000r": "M 1000 R",
        "s1000rr": "S 1000 RR",
        "s1000r": "S 1000 R 2025",
        "s1000r2022": "S 1000 R 2022",
        "f900r": "F 900 R",
        "f900xr": "F 900 XR",
        "r1300gs": "R 1300 GS",
        "r1300gs-adventure": "R 1300 GS Adventure",
        "r1250rt": "R 1250 RT",
        "r18": "R 18",
        "r18-classic": "R 18 Classic",
        "r18-b": "R 18 B",
        "r18-transcontinental": "R 18 Transcontinental",
        "r12-ninet": "R 12 nineT",
        "rninet-scrambler": "R nineT Scrambler",
    }

    SPEC_LABELS = {
        "tank_liter": [
            "dung tich binh nhien lieu",
            "dung tich binh xang",
            "dung tich binh",
            "fuel tank capacity",
            "usable tank volume",
            "tank capacity",
        ],
        "displacement_cc": [
            "dung tich xy lanh",
            "dung tich xi lanh",
            "dung tich xilanh",
            "dung tich dong co",
            "dung tich",
            "engine capacity",
            "displacement",
        ],
        "horsepower_hp": [
            "cong suat",
            "cong suat cuc dai",
            "maximum output",
            "maximum power",
            "power",
        ],
        "torque_nm": [
            "mo men xoan toi da",
            "mo men xoan",
            "maximum torque",
            "torque",
        ],
        "weight_kg": [
            "trong luong khong tai day du nhien lieu",
            "trong luong khong tai",
            "trong luong uot",
            "khoi luong uot",
            "unladen weight",
            "wet weight",
            "curb weight",
            "kerb weight",
        ],
        "dry_weight_kg": [
            "trong luong kho",
            "dry weight",
        ],
        "seat_height_mm": [
            "chieu cao yen",
            "seat height",
            "Chieu cao yen khong tai",
        ],
        "cylinders": [
            "loai dong co",
            "engine type",
            "type",
            "kieu",
        ],
    }

    def scrape(self) -> list[dict]:
        records = []
        seen_urls = set()

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[bmw] Cannot fetch listing: {e}")
            return records

        model_urls = self._extract_model_urls(soup)
        logger.info(f"[bmw] Found {len(model_urls)} candidate model URLs")

        listing_prices = self._extract_listing_prices(soup)
        logger.info(f"[bmw] Parsed {len(listing_prices)} listing prices")

        for detail_url in model_urls:
            if detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            if self._should_skip_url(detail_url):
                logger.info(f"  [skip] {detail_url}")
                continue

            record = self.empty_record()
            record["brand"] = self.brand
            record["source_url"] = detail_url
            record["availability"] = "available"
            record["category"] = self._detect_category(detail_url)

            detail_data = self._scrape_detail(detail_url)
            record.update({k: v for k, v in detail_data.items() if v not in (None, "", [])})

            if not record.get("price_vnd"):
                listing_price = listing_prices.get(detail_url)
                if listing_price not in (None, ""):
                    record["price_vnd"] = listing_price

            if not record.get("price_vnd"):
                record["price_vnd"] = "contact"

            if not record.get("model_name"):
                record["model_name"] = self._model_name_from_url(detail_url)

            record["model_name"] = self._normalize_model_name(record["model_name"], detail_url)
            record["category"] = self._detect_category(detail_url, record["model_name"])

            if self._should_skip_model(record["model_name"], detail_url):
                logger.info(f"  [skip] {record['model_name']}")
                continue

            missing = self._missing_spec_fields(record)
            if missing:
                logger.warning(
                    f"[bmw] Missing specs for {record.get('model_name')}: {', '.join(missing)}"
                )

            logger.info(
                f"  → {record.get('model_name'):28s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('tank_liter')}L | "
                f"{record.get('category')}"
            )

            records.append(record)

        logger.info(f"[bmw] Total: {len(records)} models")
        return records

    def _extract_model_urls(self, soup) -> list[str]:
        urls = []
        seen = set()

        for item in soup.select("div.modelfreewallitem"):
            link = item.select_one("a[href]")
            if not link:
                continue

            href = link.get("href", "").strip()
            if not href:
                continue

            absolute = self._normalize_url(self._absolute_url(href))
            parsed = urlparse(absolute)
            path = parsed.path

            if not self.MODEL_LINK_RE.search(path):
                continue

            if "modeloverview" in path or "technicaldata" in path:
                continue

            if self._slug_from_url(absolute) in self.EXCLUDE_MODEL_SLUGS:
                continue

            if absolute not in seen:
                urls.append(absolute)
                seen.add(absolute)

        return urls

    def _extract_listing_prices(self, soup) -> dict:
        prices = {}

        for item in soup.select("div.modelfreewallitem"):
            link = item.select_one("a[href]")
            label = item.select_one(".wall__item-prize--label")
            if not (link and label):
                continue

            url = self._normalize_url(self._absolute_url(link.get("href", "").strip()))
            if not url:
                continue

            price = self._parse_price_vnd(label.get_text(" ", strip=True))
            prices[url] = price if price else "contact"

        return prices

    def _scrape_detail(self, url: str) -> dict:
        data = {}

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[bmw] Cannot fetch detail {url}: {e}")
            return data

        name = self._scrape_detail_name(soup, url)
        if name:
            data["model_name"] = name

        price = self._scrape_price_vnd(soup)
        if price:
            data["price_vnd"] = price

        image_url = self._scrape_image_url(soup)
        if image_url:
            data["image_url"] = image_url

        tech_url = self._technical_url_from_detail(url)
        tech_specs = self._scrape_specs_from_technical_page(tech_url)

        for key, value in tech_specs.items():
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value

        if tech_specs:
            data["spec_source_type"] = "html"
            data["spec_source_url"] = tech_url

        if self._missing_spec_fields(data):
            detail_specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))
            for key, value in detail_specs.items():
                if value is not None and data.get(key) in (None, "", 0):
                    data[key] = value

        if self._missing_spec_fields(data):
            fact_specs = self._parse_animated_facts(soup)
            for key, value in fact_specs.items():
                if value is not None and data.get(key) in (None, "", 0):
                    data[key] = value
            if fact_specs and not data.get("spec_source_url"):
                data["spec_source_type"] = "html"
                data["spec_source_url"] = url

        return data

    def _scrape_specs_from_technical_page(self, url: str) -> dict:
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[bmw] Cannot fetch technical page {url}: {e}")
            return {}

        specs = {}
        for label, value in self._extract_table_pairs_from_dom(soup):
            self._parse_spec_pair(label, value, specs)

        text_specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))
        for key, value in text_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        logger.info(
            f"    [tech spec] {url.split('/models/')[-1]} | parsed={list(specs.keys())}"
        )

        return specs

    def _extract_table_pairs_from_dom(self, soup):
        pairs = []
        for row in soup.select(".table__row, div[role='row']"):
            label_el = row.select_one(".table__label")
            value_el = row.select_one(".table__value")
            if not (label_el and value_el):
                continue

            label = clean_text(label_el.get_text(" ", strip=True))
            value = clean_text(value_el.get_text(" ", strip=True))
            if label and value:
                pairs.append((label, value))

        return pairs

    def _parse_animated_facts(self, soup) -> dict:
        specs = {}
        for fact in soup.select(".cm-animated-facts__fact"):
            num_el = fact.select_one(".cm-animated-facts__fact-number")
            desc_el = fact.select_one(".cm-animated-facts__fact-description")
            if not (num_el and desc_el):
                continue

            value = self._to_number(num_el.get_text(" ", strip=True))
            if value is None:
                continue

            desc = self._strip_accents(desc_el.get_text(" ", strip=True).lower())

            # weight first: "kg trong luong xe, day nhien lieu" mentions fuel; tank before
            # displacement: "lit dung tich binh xang" mentions "dung tich"
            if "trong luong" in desc or "khoi luong" in desc or desc.startswith("kg"):
                if "weight_kg" not in specs:
                    specs["weight_kg"] = value
                    specs["weight_type"] = self._weight_type_from_label(desc) or "unknown"
            elif "100 km" in desc or "100km" in desc:
                continue  # fuel consumption ("lit/100 km"), not tank volume
            elif "binh" in desc or desc.startswith(("lit", "l ")):
                specs.setdefault("tank_liter", value)
            elif "cc" in desc or "dung tich" in desc:
                specs.setdefault("displacement_cc", value)
            elif "mo-men" in desc or "mo men" in desc or "xoan" in desc or desc.startswith("nm"):
                specs.setdefault("torque_nm", value)
            elif "chieu cao yen" in desc or "yen" in desc:
                specs.setdefault("seat_height_mm", value)
            elif "cong suat" in desc or "ma luc" in desc or desc.startswith(("hp", "ps", "kw")):
                # the fact number may be in kW ("77" + "kW (105 hp) ..."): parse it together
                # with its unit so the published HP wins and kW is never stored as HP
                power = self._parse_power_hp(f"{num_el.get_text(' ', strip=True)} {desc}")
                if power:
                    specs.setdefault("horsepower_hp", power)

        return specs

    def _parse_specs_from_text(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text = self._normalize_text(text)
        pairs = self._extract_label_value_pairs(text)

        for label, value in pairs:
            self._parse_spec_pair(label, value, specs)

        text_norm = self._strip_accents(text.lower())

        if not specs.get("tank_liter"):
            tank = self._regex_number(
                text_norm,
                r"(?:dung tich binh nhien lieu|dung tich binh xang|fuel tank capacity|usable tank volume|tank capacity)\s*:?\s*([\d.,]+)\s*(?:l|lit|liter|litre)",
            )
            if tank:
                specs["tank_liter"] = tank

        if not specs.get("displacement_cc"):
            displacement = self._regex_number(
                text_norm,
                r"(?:^|\n)(?:dung tich|dung tich dong co|dung tich xi lanh|dung tich xy lanh|displacement|engine capacity)\s*:?\s*([\d.,]+)\s*cc",
            )
            if displacement:
                specs["displacement_cc"] = displacement

        if not specs.get("horsepower_hp"):
            power_value = self._regex_value(
                text_norm,
                r"(?:cong suat|cong suat cuc dai|power|maximum output|maximum power)\s*:?\s*(.+?)(?=\n|mo men|torque|ty so|$)",
            )
            power = self._parse_power_hp(power_value or "")
            if power:
                specs["horsepower_hp"] = power

        if not specs.get("torque_nm"):
            torque_value = self._regex_value(
                text_norm,
                r"(?:mo men xoan toi da|mo men xoan|maximum torque|torque)\s*:?\s*(.+?)(?=\n|ty so|hoa tron|fuel|$)",
            )
            torque = self._parse_torque_nm(torque_value or "")
            if torque:
                specs["torque_nm"] = torque

        if not specs.get("seat_height_mm"):
            seat = self._regex_number(
                text_norm,
                r"(?:chieu cao yen|seat height)\s*:?\s*([\d.,]+)\s*mm",
            )
            if seat:
                specs["seat_height_mm"] = seat

        if not specs.get("weight_kg"):
            weight_value = self._regex_value(
                text_norm,
                r"(?:trong luong khong tai day du nhien lieu|trong luong khong tai|trong luong uot|khoi luong uot|unladen weight|wet weight|kerb weight|curb weight)\s*:?\s*(.+?)(?=\n|tong trong luong|tai trong|$)",
            )
            weight = self._parse_weight_kg(weight_value or "")
            if weight:
                specs["weight_kg"] = weight
                specs["weight_type"] = "wet"

        if not specs.get("cylinders"):
            engine_value = self._regex_value(
                text_norm,
                r"(?:loai dong co|engine type)\s*:?\s*(.+?)(?=\n|duong kinh|dung tich|bore|displacement|$)",
            )
            cylinders = self._parse_cylinders(engine_value or "")
            if cylinders:
                specs["cylinders"] = cylinders

        return specs

    def _extract_label_value_pairs(self, text: str):
        lines = []
        for raw_line in text.splitlines():
            line = clean_text(raw_line)
            if line:
                lines.append(line)

        known_labels = sorted(self._all_known_labels(), key=len, reverse=True)
        pairs = []

        for i, line in enumerate(lines[:-1]):
            label_norm = self._normalize_label(line)
            if not label_norm:
                continue

            if any(label_norm == known or label_norm.startswith(known) for known in known_labels):
                value = lines[i + 1]
                if value and not self._is_probable_heading(value):
                    pairs.append((line, value))

        return pairs

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)

        if not value_clean:
            return

        if self._matches(label_norm, "tank_liter"):
            tank = self._parse_fuel_liter(value_clean)
            if tank:
                specs["tank_liter"] = tank
            return

        if self._matches(label_norm, "cylinders"):
            cylinders = self._parse_cylinders(value_clean)
            if cylinders:
                specs["cylinders"] = cylinders
            return

        if self._matches(label_norm, "displacement_cc"):
            displacement = self._parse_displacement_cc(value_clean)
            if displacement:
                specs["displacement_cc"] = displacement
            return

        if self._matches(label_norm, "horsepower_hp"):
            power = self._parse_power_hp(value_clean)
            if power:
                specs["horsepower_hp"] = power
            return

        if self._matches(label_norm, "torque_nm"):
            torque = self._parse_torque_nm(value_clean)
            if torque:
                specs["torque_nm"] = torque
            return

        if self._matches(label_norm, "seat_height_mm"):
            seat = self._parse_length_mm(value_clean)
            if seat:
                specs["seat_height_mm"] = seat
            return

        if "trong luong" in label_norm or "khoi luong" in label_norm or self._matches(label_norm, "weight_kg"):
            self._apply_weight(specs, label_norm, value_clean)
            return

    # wet (ready to ride, fuelled) overrides dry when the page lists both (project data rules)
    WEIGHT_PRIORITY = {"wet": 3, "dry": 1}

    def _weight_type_from_label(self, label_norm: str):
        if any(t in label_norm for t in ["tong trong luong", "cho phep", "tai trong", "permitted", "payload"]):
            return None  # gross / permitted / payload, not the bike's weight
        if "kho" in label_norm.split() or "dry" in label_norm:
            return "dry"
        if any(t in label_norm for t in [
            "san sang van hanh", "nhien lieu", "uot", "khong tai", "ban than",
            "unladen", "wet", "kerb", "curb", "ready to ride",
        ]):
            return "wet"
        return None

    def _apply_weight(self, specs: dict, label_norm: str, value: str):
        wtype = self._weight_type_from_label(label_norm)
        if not wtype:
            return
        weight = self._parse_weight_kg(value)
        if not weight:
            return
        if self.WEIGHT_PRIORITY[wtype] > self.WEIGHT_PRIORITY.get(specs.get("weight_type"), 0):
            specs["weight_kg"] = weight
            specs["weight_type"] = wtype

    def _scrape_detail_name(self, soup, url: str):
        slug = self._slug_from_url(url)
        if slug in self.MODEL_NAME_OVERRIDES:
            return self.MODEL_NAME_OVERRIDES[slug]

        og_title = soup.select_one("meta[property='og:title']")
        if og_title:
            text = clean_text(og_title.get("content", ""))
            text = self._clean_bmw_title(text)
            if text:
                return text

        for selector in ["h1", ".headline", ".ds2-model-card--title"]:
            el = soup.select_one(selector)
            if el:
                text = self._clean_bmw_title(el.get_text(" ", strip=True))
                if text and not text.lower().startswith("thông số"):
                    return text

        return None

    def _clean_bmw_title(self, text: str):
        text = clean_text(text or "")
        text = re.sub(r"^BMW\s+", "", text, flags=re.I)
        text = re.sub(r"\s*\|\s*BMW Motorrad.*$", "", text, flags=re.I)
        text = re.sub(r"^The BMW\s+", "", text, flags=re.I)
        return clean_text(text)

    def _scrape_price_vnd(self, soup):
        text = soup.get_text(" ", strip=True)
        prices = []

        for raw in re.findall(r"(?:Từ\s*)?\d{1,3}(?:\.\d{3}){2,}\s*VND", text, flags=re.I):
            price = self._parse_price_vnd(raw)
            if price:
                prices.append(price)

        if prices:
            return min(prices)

        # Pre-order / launch price, e.g. "GIÁ NHẬN ĐẶT SỚM TỪ 689 TRIỆU ĐỒNG" — counts as the
        # official price (design decision 2026-10-06). Only "giá ... từ N triệu" to avoid promo text.
        m = re.search(r"giá[^.\d]{0,40}?từ\s*(\d{2,4}(?:[.,]\d{1,3})?)\s*triệu", text, flags=re.I)
        if m:
            price = float(m.group(1).replace(",", ".")) * 1_000_000
            if 50_000_000 <= price <= 5_000_000_000:
                return price

        return None

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one("meta[property='og:image']")
            or soup.select_one("img[src*='/content/dam/']")
            or soup.select_one("img[src]")
        )

        if not img:
            return None

        src = img.get("content") or img.get("src") or img.get("data-src")
        return self._absolute_url(src) if src else None

    def _technical_url_from_detail(self, detail_url: str):
        parsed = urlparse(detail_url)
        path = parsed.path

        if path.endswith("/technicaldata.html"):
            return detail_url

        if path.endswith(".html"):
            path = path[:-5] + "/technicaldata.html"
        else:
            path = path.rstrip("/") + "/technicaldata.html"

        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _parse_price_vnd(self, raw: str):
        if not raw:
            return None

        raw = raw.replace("VNĐ", "VND")
        if "VND" not in raw.upper():
            return None

        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None

        price = float(digits)
        return price if 50_000_000 <= price <= 5_000_000_000 else None

    def _parse_displacement_cc(self, value: str):
        cc_match = re.search(rf"({NUM})\s*c\.?c\.?m?\b", value.lower())
        if cc_match:
            return self._to_number(cc_match.group(1))

        return None

    def _parse_power_hp(self, value: str):
        # accent-strip so "48 mã lực" matches "ma luc" — the published HP wins over kW conversion
        value_lower = self._strip_accents(value.lower())

        hp_match = re.search(rf"({NUM})\s*(?:hp|ps|bhp|ma luc)\b", value_lower)
        if hp_match:
            return self._to_number(hp_match.group(1))

        kw_match = re.search(rf"({NUM})\s*kw\b", value_lower)
        if kw_match:
            kw = float(self._to_number(kw_match.group(1)))
            return round(kw * 1.34102, 1)

        return None

    def _parse_torque_nm(self, value: str):
        nm_match = re.search(rf"({NUM})\s*(?:n\s*[.\-•]?\s*m|nm)\b", value.lower())
        if nm_match:
            return self._to_number(nm_match.group(1))

        return None

    def _parse_length_mm(self, value: str):
        value_lower = value.lower()

        mm_match = re.search(rf"({NUM})\s*mm\b", value_lower)
        if mm_match:
            return self._to_number(mm_match.group(1))

        return self._first_number(value_lower)

    def _parse_weight_kg(self, value: str):
        value_lower = value.lower()

        kg_match = re.search(rf"({NUM})\s*kg\b", value_lower)
        if kg_match:
            return self._to_number(kg_match.group(1))

        return self._first_number(value_lower)

    def _parse_fuel_liter(self, value: str):
        liter_match = re.search(
            rf"({NUM})\s*(?:lit(?:re|er)?s?|l[ií]t|l)(?![a-zà-ỹ])",
            value.lower(),
        )
        if liter_match:
            return self._to_number(liter_match.group(1))

        return None

    def _parse_cylinders(self, value: str):
        # "hai xi-lanh", "2 xy-lanh", "4 xilanh" -> "hai xi lanh", "2 xi lanh", "4 xi lanh"
        value_norm = self._strip_accents(value.lower()).replace("-", " ")
        value_norm = re.sub(r"\bx[iy]\s*lanh\b", "xi lanh", value_norm)

        if any(token in value_norm for token in ["mot xi lanh", "1 xi lanh", "single cylinder", "single-cylinder"]):
            return 1

        if any(token in value_norm for token in ["hai xi lanh", "2 xi lanh", "boxer hai", "parallel twin", "inline twin", "two-cylinder", "twin cylinder"]):
            return 2

        if any(token in value_norm for token in ["ba xi lanh", "3 xi lanh", "three-cylinder"]):
            return 3

        if any(token in value_norm for token in ["bon xi lanh", "4 xi lanh", "four-cylinder", "inline-four", "four cylinder", "bon xi-lanh"]):
            return 4

        if any(token in value_norm for token in ["sau xi lanh", "6 xi lanh", "six-cylinder"]):
            return 6

        match = re.search(r"(\d+)\s*[- ]?(?:xi lanh|xy lanh|xilanh|cylinder|xi-lanh)", value_norm)
        if match:
            return int(match.group(1))

        return None

    def _first_number(self, raw: str):
        if not raw:
            return None

        match = re.search(NUM, str(raw))
        if not match:
            return None

        return self._to_number(match.group(0))

    def _regex_value(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._normalize_text(match.group(1))

    def _regex_number(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._first_number(match.group(1))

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

    def _number_to_int_or_float(self, raw):
        return self._to_number(raw)

    def _matches(self, label_norm: str, field: str):
        if field == "tank_liter":
            return any(keyword in label_norm for keyword in self.SPEC_LABELS["tank_liter"])

        if field == "displacement_cc":
            forbidden = ["binh", "nhien lieu", "xang", "fuel", "tank"]
            if any(token in label_norm for token in forbidden):
                return False

            return (
                label_norm == "dung tich"
                or any(keyword in label_norm for keyword in self.SPEC_LABELS["displacement_cc"])
            )

        return any(keyword in label_norm for keyword in self.SPEC_LABELS[field])

    def _all_known_labels(self):
        labels = []
        for keywords in self.SPEC_LABELS.values():
            labels.extend(keywords)
        return labels

    def _missing_spec_fields(self, record: dict):
        return [field for field in self.SPEC_FIELDS if record.get(field) in (None, "")]

    def _normalize_label(self, label: str):
        label = clean_text(label).lower()
        label = self._strip_accents(label)
        label = label.replace("&", "and")
        label = re.sub(r"[^a-z0-9\s]", " ", label)
        label = re.sub(r"\s+", " ", label).strip()
        return label

    def _normalize_text(self, text: str):
        text = (text or "").replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s+", "\n", text)
        text = re.sub(r"\n+", "\n", text)
        return text.strip()

    def _is_probable_heading(self, text: str):
        text_norm = self._normalize_label(text)
        return text_norm in {
            "dong co",
            "hieu suat",
            "kich thuoc",
            "trong luong",
            "phanh",
            "he thong dien",
            "thong so ky thuat",
        }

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

    def _absolute_url(self, href: str):
        if not href:
            return None
        return href if href.startswith("http") else urljoin(BASE, href)

    def _normalize_url(self, url: str):
        if not url:
            return None

        parsed = urlparse(url)
        path = re.sub(r"/+", "/", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _slug_from_url(self, url: str):
        slug = urlparse(url).path.split("/")[-1].replace(".html", "")
        return slug.lower()

    def _model_name_from_url(self, url: str):
        slug = self._slug_from_url(url)
        return self.MODEL_NAME_OVERRIDES.get(slug, slug.replace("-", " ").upper())

    def _normalize_model_name(self, name: str, url: str = ""):
        slug = self._slug_from_url(url)
        if slug in self.MODEL_NAME_OVERRIDES:
            return self.MODEL_NAME_OVERRIDES[slug]

        name = clean_text(name or "")
        name = re.sub(r"^BMW\s+", "", name, flags=re.I).strip()
        name = re.sub(r"^The BMW\s+", "", name, flags=re.I).strip()

        return name

    def _should_skip_url(self, url: str):
        slug = self._slug_from_url(url)
        if slug in self.EXCLUDE_MODEL_SLUGS:
            return True
        target = url.lower()
        return any(keyword in target for keyword in self.EXCLUDE_KEYWORDS)

    def _should_skip_model(self, model_name: str, url: str):
        slug = self._slug_from_url(url)
        if slug in self.EXCLUDE_MODEL_SLUGS:
            return True
        name_norm = self._normalize_label(model_name or "")
        if name_norm == "r ninet":
            return True
        target = self._strip_accents(f"{model_name} {url}".lower())
        return any(keyword in target for keyword in self.EXCLUDE_KEYWORDS)

    def _detect_category(self, url: str, model_name: str | None = None):
        target = self._strip_accents(f"{url} {model_name or ''}".lower())

        if "m1000r" in target:
            return "naked"
        if "s1000rr" in target:
            return "sport"
        if "f900xr" in target:
            return "touring"
        if "s1000r" in target or "f900r" in target:
            return "naked"
        if "r1300gs" in target or "gs-adventure" in target:
            return "adventure"
        if "r1250rt" in target:
            return "touring"
        if "r12-ninet" in target:
            return "classic"
        if "rninet-scrambler" in target or "scrambler" in target:
            return "scrambler"
        if "r18" in target:
            return "cruiser"

        return "other"
