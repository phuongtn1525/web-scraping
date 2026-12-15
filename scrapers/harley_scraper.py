from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS, HARLEY_HEADERS
import html
import re

logger = get_logger(__name__)

DEALER_BASE = "https://harleyvietnam.vn"
HD_BASE = "https://www.harley-davidson.com"
DEFAULT_URL = "https://harleyvietnam.vn/vi/showroom"

class HarleyScraper(BaseScraper):
    brand = "harley_davidson"
    base_url = BRAND_URLS.get(
        "harley_davidson",
        BRAND_URLS.get("harley", DEFAULT_URL),
    )

    OFFICIAL_VN_MODEL_URLS = [
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55194/flhrxsroadkingspecial",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55195/2025flhxstreetglide",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55196/2025fltrxroadglide",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55234/2025fltrxstsecvoroadglidest",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55235/2025fltrxsecvoroadglide",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55236/2024flhxsecvostreetglide",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55247/2025flhxstreetglideultra",

        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55233/fxbrbreakout",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55237/flfbfatboy",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55238/flhcheritageclassic",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55239/fxlrslowriders",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55240/fxlrstlowriderst",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/55246/fxbbsstreetbob",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/182880/flfbfatboygrayghost",

        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1318/55244/ra1250spanamericast",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1318/55243/ra1250spanamericaspecial",

        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/2/55241/rh975snightsterspecial",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/2/55242/rh975nightster",
        "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/2/55245/rh1250ssportsters",
    ]

    HD_PRICE_INDEX_URLS = [
        "https://www.harley-davidson.com/vn/vi/motorcycles/index.html",
        "https://www.harley-davidson.com/vn/vi/motorcycles/2026/index.html",
        "https://www.harley-davidson.com/vn/vi/motorcycles/2025/index.html",
    ]

    HD_DETAIL_SPEC_FALLBACKS = {
        "Street Glide": "https://www.harley-davidson.com/vn/vi/motorcycles/2025/street-glide.html?color=m07b",
        "Road Glide": "https://www.harley-davidson.com/vn/vi/motorcycles/2025/road-glide.html?color=m04b",
        "CVO Road Glide ST": "https://www.harley-davidson.com/vn/vi/motorcycles/2025/cvo-road-glide-st.html?color=m34b",
        "Pan America 1250 ST": "https://www.harley-davidson.com/vn/vi/motorcycles/2025/pan-america-1250-st.html?color=m04b",
        "Pan America 1250 Special": "https://www.harley-davidson.com/vn/vi/motorcycles/pan-america-1250-special.html",
    }

    USE_REMOTE_HD_OFFICIAL = True

    SPEC_FIELDS = (
        "displacement_cc",
        "cylinders",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    )

    DEALER_SLUG_MAP = {
        "flhrxsroadkingspecial": ("Road King Special", "road-king-special"),
        "2025flhxstreetglide": ("Street Glide", "street-glide"),
        "2025fltrxroadglide": ("Road Glide", "road-glide"),
        "2025fltrxstsecvoroadglidest": ("CVO Road Glide ST", "cvo-road-glide-st"),
        "2025fltrxsecvoroadglide": ("CVO Road Glide", "cvo-road-glide"),
        "2024flhxsecvostreetglide": ("CVO Street Glide", "cvo-street-glide"),
        "2025flhxstreetglideultra": ("Street Glide Ultra", "street-glide-ultra"),

        "fxbrbreakout": ("Breakout", "breakout"),
        "flfbfatboy": ("Fat Boy", "fat-boy"),
        "flhcheritageclassic": ("Heritage Classic", "heritage-classic"),
        "fxlrslowriders": ("Low Rider S", "low-rider-s"),
        "fxlrstlowriderst": ("Low Rider ST", "low-rider-st"),
        "fxbbsstreetbob": ("Street Bob", "street-bob"),
        "flfbfatboygrayghost": ("Fat Boy Gray Ghost", "fat-boy-gray-ghost"),

        "ra1250spanamericast": ("Pan America 1250 ST", "pan-america-1250-st"),
        "ra1250spanamericaspecial": ("Pan America 1250 Special", "pan-america-1250-special"),

        "rh975snightsterspecial": ("Nightster Special", "nightster-special"),
        "rh975nightster": ("Nightster", "nightster"),
        "rh1250ssportsters": ("Sportster S", "sportster-s"),
    }

    CATEGORY_BY_GROUP_ID = {
        "1365": "touring",
        "1316": "cruiser",
        "1318": "adventure",
        # harleyvietnam.vn files the Sportster family (Nightster, Sportster S) under its "Sport"
        # group, but they are cruisers (low seat, ~90-120 HP, 220+ kg) — map to the cross-brand
        # segment, not Harley's marketing label (design decision 2026-10-11)
        "2": "cruiser",
    }

    CATEGORY_KEYWORDS = {
        "touring": ["road king", "street glide", "road glide", "ultra", "cvo"],
        "cruiser": ["breakout", "fat boy", "heritage", "low rider", "street bob",
                    "nightster", "sportster"],
        "adventure": ["pan america"],
    }

    def scrape(self) -> list[dict]:
        data = []
        seen_urls = set()

        price_index = self._build_price_index()

        dealer_models = self._get_dealer_models()
        logger.info(f"[harley] Official VN dealer models: {len(dealer_models)}")

        for item in dealer_models:
            detail_url = item["source_url"]

            if detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            record = self.empty_record()
            record["model_name"] = item["model_name"]
            record["source_url"] = detail_url
            record["availability"] = "available"
            record["category"] = item["category"]

            detail_data = self._scrape_dealer_detail(detail_url)
            record.update({k: v for k, v in detail_data.items() if v not in (None, "", [])})

            record["model_name"] = item["model_name"]
            record["category"] = item["category"]

            # harley-davidson.com/vn/vi is H-D's official VN page; the record's page is the dealer.
            fallback_data = self._scrape_hd_detail_fallback(record["model_name"])
            self.fill_missing(record, fallback_data, "oem_vn", fallback_data.get("spec_fallback_url"))

            price_info = self._find_price_for_model(
                model_name=record["model_name"],
                hd_slug=item["hd_slug"],
                price_index=price_index,
            )

            if price_info:
                record["price_vnd"] = price_info["price_vnd"]
                record["price_source_url"] = price_info["price_source_url"]
                record["price_source_year"] = price_info["price_source_year"]
                record["price_status"] = "listed"
                self.mark_field_source(record, "price_vnd", "oem_vn", price_info["price_source_url"])
            else:
                model_page_data = self._scrape_hd_model_page_by_slug(item["hd_slug"])
                self.fill_missing(
                    record, model_page_data, "oem_vn",
                    model_page_data.get("price_source_url") or model_page_data.get("spec_fallback_url"),
                )

                if record.get("price_vnd"):
                    record["price_status"] = "listed"
                else:
                    record["price_status"] = "not_listed" if getattr(self, "_hd_price_index_fetched", False) else "official_price_blocked"

            if not record.get("price_vnd"):
                record["price_vnd"] = "contact"

            if not record.get("cylinders"):
                record["cylinders"] = 2

            missing = self._missing_spec_fields(record)
            if missing:
                logger.warning(
                    f"[harley] Missing specs for {record.get('model_name')}: {', '.join(missing)}"
                )

            logger.info(
                f"  → {record.get('model_name'):30s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('category')}"
            )

            data.append(record)

        logger.info(f"[harley] Total: {len(data)} models")
        return data

    def _get_dealer_models(self):
        models = []

        for url in self.OFFICIAL_VN_MODEL_URLS:
            normalized_url = self._normalize_url(url)
            slug = self._dealer_slug(normalized_url)
            group_id = self._dealer_group_id(normalized_url)

            model_name, hd_slug = self.DEALER_SLUG_MAP.get(
                slug,
                (self._model_name_from_slug(slug), self._dealer_slug_to_hd_slug(slug)),
            )

            models.append(
                {
                    "model_name": self._normalize_model_name(model_name),
                    "source_url": normalized_url,
                    "dealer_slug": slug,
                    "hd_slug": hd_slug,
                    "category": self.CATEGORY_BY_GROUP_ID.get(
                        group_id,
                        self._detect_category(model_name, normalized_url),
                    ),
                }
            )

        return models

    def _scrape_dealer_detail(self, url: str) -> dict:
        data = {}

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[harley] Cannot fetch dealer detail {url}: {e}")
            return data

        image_url = self._scrape_image_url(soup)
        if image_url:
            data["image_url"] = image_url

        colors = self._scrape_colors(soup)
        if colors:
            data["colors"] = "; ".join(colors)

        specs = self._parse_specs_from_dom(soup)

        text_specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))
        for key, value in text_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        for key, value in specs.items():
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value

        if specs:
            data["spec_source_type"] = "dealer_html"
            data["spec_source_url"] = url

        return data

    def _parse_specs_from_dom(self, soup) -> dict:
        specs = {}

        for item in soup.select("li.content-description"):
            label_el = item.select_one(".sub-title")
            value_el = item.select_one(".sub-description")

            if not label_el or not value_el:
                continue

            label = clean_text(label_el.get_text(" ", strip=True))

            value = value_el.get_text("", strip=True)
            value = html.unescape(value)
            value = clean_text(value)

            if not label or not value:
                continue

            self._parse_spec_pair(label, value, specs)

        return specs

    def _hd_request_headers(self, url: str):
        headers = {}
        try:
            headers.update(HARLEY_HEADERS)
        except Exception:
            pass

        headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "Referer": "https://www.harley-davidson.com/vn/vi/index.html",
                "Upgrade-Insecure-Requests": "1",
            }
        )
        return headers

    def _fetch_hd_html(self, url: str):
        headers = self._hd_request_headers(url)
        attempts = []

        try:
            from curl_cffi import requests as curl_requests
            resp = curl_requests.get(
                url,
                headers=headers,
                impersonate="chrome124",
                timeout=35,
            )
            if resp.status_code == 200 and resp.text:
                return resp.text, "curl_cffi"
            attempts.append(f"curl_cffi:{resp.status_code}")
        except ModuleNotFoundError:
            attempts.append("curl_cffi_missing:pip install curl_cffi")
        except Exception as e:
            attempts.append(f"curl_cffi:{e}")

        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(extra_http_headers=headers)
                response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                html_text = page.content()
                status = response.status if response else None
                browser.close()
                if status == 200 and html_text:
                    return html_text, "playwright"
                attempts.append(f"playwright:{status}")
        except ModuleNotFoundError:
            attempts.append("playwright_missing:pip install playwright && playwright install chromium")
        except Exception as e:
            attempts.append(f"playwright:{e}")

        try:
            resp = self.get(url, headers=headers)
            status_code = getattr(resp, "status_code", 200)
            if status_code == 200 and getattr(resp, "text", ""):
                return resp.text, "base_scraper"
            attempts.append(f"base_scraper:{status_code}")
        except Exception as e:
            attempts.append(f"base_scraper:{e}")

        try:
            import requests
            with requests.Session() as session:
                resp = session.get(url, headers=headers, timeout=35)
                if resp.status_code == 200 and resp.text:
                    return resp.text, "requests"
                attempts.append(f"requests:{resp.status_code}")
        except Exception as e:
            attempts.append(f"requests:{e}")

        try:
            import subprocess
            cmd = [
                "curl",
                "-L",
                "--compressed",
                "--max-time",
                "45",
                "-A",
                headers.get("User-Agent", "Mozilla/5.0"),
                "-H",
                f"Accept: {headers.get('Accept', '*/*')}",
                "-H",
                f"Accept-Language: {headers.get('Accept-Language', 'vi-VN,vi;q=0.9')}",
                "-H",
                f"Referer: {headers.get('Referer', 'https://www.harley-davidson.com/vn/vi/index.html')}",
                url,
            ]
            completed = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
            html_text = completed.stdout or ""
            if completed.returncode == 0 and html_text and "harley" in html_text.lower():
                return html_text, "system_curl"
            attempts.append(f"system_curl:returncode={completed.returncode}")
        except Exception as e:
            attempts.append(f"system_curl:{e}")

        logger.warning(f"[harley] Official HD fetch failed {url}: {' | '.join(attempts)}")
        return None, None

    def _build_price_index(self):
        price_index = {}
        self._hd_price_index_fetched = False
        self._hd_price_index_sources = []

        if not self.USE_REMOTE_HD_OFFICIAL:
            logger.warning("[harley] USE_REMOTE_HD_OFFICIAL is False; official price fallback disabled")
            return price_index

        for url in self.HD_PRICE_INDEX_URLS:
            year = self._year_from_hd_url(url)
            html_text, fetch_source = self._fetch_hd_html(url)
            if not html_text:
                continue

            self._hd_price_index_fetched = True
            self._hd_price_index_sources.append(url)

            soup = make_soup(html_text)
            entries = []
            entries.extend(self._parse_embedded_json_prices(html_text, year, url))
            entries.extend(self._parse_visible_listing_prices(soup, url, year))

            for entry in entries:
                key = self._slug_to_key(entry["hd_slug"])
                price_index.setdefault(key, entry)

        logger.info(
            f"[harley] Price index built from web: {len(price_index)} entries | "
            f"sources={len(self._hd_price_index_sources)}"
        )
        return price_index

    def _parse_embedded_json_prices(self, html_text: str, year: str, source_url: str = None):
        entries = []

        if not html_text:
            return entries

        patterns = [
            re.compile(
                r'"name"\s*:\s*"(?P<name>[^"]+)".{0,3500}?"urlPath"\s*:\s*"(?P<url>[^"]+)".{0,3500}?"priceFormatted"\s*:\s*"(?P<price>[^"]*)"',
                flags=re.S,
            ),
            re.compile(
                r'"urlPath"\s*:\s*"(?P<url>[^"]+)".{0,3500}?"name"\s*:\s*"(?P<name>[^"]+)".{0,3500}?"priceFormatted"\s*:\s*"(?P<price>[^"]*)"',
                flags=re.S,
            ),
        ]

        seen = set()
        for pattern in patterns:
            for match in pattern.finditer(html_text):
                raw_name = html.unescape(match.group("name"))
                url_path = html.unescape(match.group("url"))
                raw_price = html.unescape(match.group("price"))

                hd_slug = self._hd_slug_from_url_path(url_path)
                if not hd_slug:
                    continue

                price = self._parse_price_vnd(raw_price)
                if not price:
                    continue

                key = (hd_slug, price)
                if key in seen:
                    continue
                seen.add(key)

                entries.append(
                    {
                        "model_name": self._normalize_model_name(raw_name),
                        "hd_slug": hd_slug,
                        "price_vnd": price,
                        "price_source_url": self._absolute_hd_url(url_path),
                        "price_source_year": year,
                    }
                )

        return entries

    def _parse_visible_listing_prices(self, soup, source_url: str, year: str):
        entries = []
        lines = [clean_text(line) for line in soup.get_text("\n", strip=True).splitlines()]
        lines = [line for line in lines if line]

        for i, line in enumerate(lines):
            price = self._parse_price_vnd(line)
            if not price:
                continue

            model_name = None
            for j in range(i - 1, max(-1, i - 8), -1):
                if self._looks_like_model_name(lines[j]):
                    model_name = lines[j]
                    break

            if not model_name:
                continue

            link_url = self._find_hd_link_for_name(soup, model_name)
            hd_slug = self._hd_slug_from_url_path(link_url or "")

            if not hd_slug:
                hd_slug = self._slugify(self._normalize_model_name(model_name))

            entries.append(
                {
                    "model_name": self._normalize_model_name(model_name),
                    "hd_slug": hd_slug,
                    "price_vnd": price,
                    "price_source_url": link_url or source_url,
                    "price_source_year": year,
                }
            )

        return entries

    def _find_price_for_model(self, model_name: str, hd_slug: str, price_index: dict):
        keys = [
            self._slug_to_key(hd_slug),
            self._model_key(model_name),
        ]

        for key in keys:
            if key in price_index:
                return price_index[key]

        return None

    def _scrape_hd_model_page_by_slug(self, hd_slug: str) -> dict:
        best_data = {}
        if not self.USE_REMOTE_HD_OFFICIAL or not hd_slug:
            return best_data

        for url in self._official_detail_urls_for_slug(hd_slug):
            html_text, fetch_source = self._fetch_hd_html(url)
            if not html_text:
                continue

            page_data = {}
            soup = make_soup(html_text)
            specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))
            json_specs = self._parse_specs_from_embedded_json(html_text)
            for key, value in json_specs.items():
                if value is not None and specs.get(key) in (None, "", 0):
                    specs[key] = value

            for key, value in specs.items():
                if value is not None:
                    page_data[key] = value

            price = self._scrape_hd_detail_price_from_html(html_text)
            if price:
                page_data["price_vnd"] = price
                page_data["price_source_url"] = url
                page_data["price_source_year"] = self._year_from_hd_url(url)

            if page_data:
                page_data["spec_fallback_url"] = url
                page_data["spec_fallback_market"] = "VN_official"
                page_data["spec_fallback_source_type"] = fetch_source or "official_hd_detail_html"
                if price:
                    return page_data
                if not best_data:
                    best_data = page_data

        return best_data

    def _official_detail_urls_for_slug(self, hd_slug: str):
        return [
            f"{HD_BASE}/vn/vi/motorcycles/{hd_slug}.html",
            f"{HD_BASE}/vn/vi/motorcycles/2026/{hd_slug}.html",
            f"{HD_BASE}/vn/vi/motorcycles/2025/{hd_slug}.html",
            f"{HD_BASE}/vn/vi/motorcycles/2024/{hd_slug}.html",
        ]

    def _scrape_hd_detail_fallback(self, model_name: str) -> dict:
        url = self.HD_DETAIL_SPEC_FALLBACKS.get(model_name)
        if not url:
            return {}

        data = {}

        if not self.USE_REMOTE_HD_OFFICIAL:
            return data

        html_text, fetch_source = self._fetch_hd_html(url)
        if not html_text:
            return data

        soup = make_soup(html_text)
        specs = self._parse_specs_from_text(soup.get_text("\n", strip=True))

        json_specs = self._parse_specs_from_embedded_json(html_text)
        for key, value in json_specs.items():
            if value is not None and specs.get(key) in (None, "", 0):
                specs[key] = value

        for key, value in specs.items():
            if value is not None:
                data[key] = value

        price = self._scrape_hd_detail_price_from_html(html_text)
        if price:
            data["price_vnd"] = price
            data["price_source_url"] = url
            data["price_source_year"] = self._year_from_hd_url(url)

        if data:
            data["spec_fallback_url"] = url
            data["spec_fallback_market"] = "VN_official"
            data["spec_fallback_source_type"] = f"official_hd_detail_{fetch_source}"

        return data

    def _parse_specs_from_embedded_json(self, html_text: str) -> dict:
        specs = {}

        if not html_text:
            return specs

        text = html.unescape(html_text)
        text = text.replace("\\u002F", "/").replace("\\/", "/")
        text = text.replace("\\u003Csup\\u003E3\\u003C/sup\\u003E", "3")
        text = text.replace("<sup>3</sup>", "3")

        text = text.replace("\\n", "\n").replace("\\t", " ")
        text_norm = self._strip_accents(text.lower())

        if not specs.get("displacement_cc"):
            match = re.search(
                r"(?:displacement|dung tich xi lanh|do dich chuyen)[^0-9]{0,80}"
                r"(\d{1,3}(?:[.,]\d{3})|\d{3,5})\s*(?:cc|cm3|cm\s*3)",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["displacement_cc"] = self._parse_displacement_cc(match.group(1) + " cc")

        if not specs.get("torque_nm"):
            match = re.search(
                r"(?:engine torque|mo men xoan cua dong co|mo men xoan)[^0-9]{0,100}"
                r"(\d+(?:[.,]\d+)?)\s*(?:n\s*\.?\s*m|nm)\b",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["torque_nm"] = self._parse_torque_nm(match.group(1) + " Nm")

        if not specs.get("horsepower_hp"):
            match = re.search(
                r"(?:horsepower|ma luc|power)[^0-9]{0,100}"
                r"(\d+(?:[.,]\d+)?)\s*(?:hp|ma luc|ps|bhp)\b",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["horsepower_hp"] = self._parse_power_hp(match.group(1) + " HP")

        if not specs.get("seat_height_mm"):
            match = re.search(
                r"(?:seat height|chieu cao yen)[^0-9]{0,120}"
                r"(\d{2,4}(?:[.,]\d+)?)\s*mm\b",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["seat_height_mm"] = self._parse_length_mm(match.group(1) + " mm")

        if not specs.get("weight_kg"):
            match = re.search(
                r"(?:running order|wet weight|curb weight|kerb weight|tai trong trong tinh trang hoat dong binh thuong)[^0-9]{0,150}"
                r"(\d{2,4}(?:[.,]\d+)?)\s*kg\b",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["weight_kg"] = self._parse_weight_kg(match.group(1) + " kg")

        if not specs.get("tank_liter"):
            match = re.search(
                r"(?:fuel capacity|fuel tank capacity|dung tich binh xang|dung tich nhien lieu)[^0-9]{0,120}"
                r"(\d+(?:[.,]\d+)?)\s*(?:l|lit|liter|litre)\b",
                text_norm,
                flags=re.S,
            )
            if match:
                specs["tank_liter"] = self._parse_fuel_liter(match.group(1) + " l")

        return specs

    def _scrape_hd_detail_price_from_html(self, html_text: str):
        if not html_text:
            return None

        text = html.unescape(html_text)
        text = text.replace("\\u20ab", "₫")

        for raw in re.findall(r'"priceFormatted"\s*:\s*"([^"]+)"', text, flags=re.I):
            price = self._parse_price_vnd(raw)
            if price:
                return price

        for raw in re.findall(
            r"(?:Có giá từ|Giá từ|Từ)?\s*\d{1,3}(?:[.,]\d{3}){2,}\s*(?:₫|đ|VND)",
            text,
            flags=re.I,
        ):
            price = self._parse_price_vnd(raw)
            if price:
                return price

        return None

    def _parse_specs_from_text(self, text: str) -> dict:
        specs = {}

        if not text:
            return specs

        text = self._normalize_text(text)
        lines = [clean_text(line) for line in text.splitlines() if clean_text(line)]

        for label, value in self._extract_label_value_pairs(lines):
            self._parse_spec_pair(label, value, specs)

        text_norm = self._strip_accents(text.lower())

        if not specs.get("tank_liter"):
            value = self._regex_value(
                text_norm,
                r"(?:dung tich binh xang|dung tich nhien lieu|fuel capacity|fuel tank capacity)\s*:?\s*([\d.,]+)\s*(?:l|lit|liter|litre)",
            )
            parsed = self._parse_fuel_liter(value or "")
            if parsed:
                specs["tank_liter"] = parsed

        if not specs.get("displacement_cc"):
            value = self._regex_value(
                text_norm,
                r"(?:dung tich xi lanh|do dich chuyen|displacement)\s*:?\s*([\d.,]+)\s*(?:cc|cm\s*3|cm3|cm\^3|cm\^\{3\})",
            )
            parsed = self._parse_displacement_cc(value or "")
            if parsed:
                specs["displacement_cc"] = parsed

        if not specs.get("torque_nm"):
            value = self._regex_value(
                text_norm,
                r"(?:mo men xoan cua dong co|mo men xoan|torque)\s*:?\s*([\d.,]+)\s*nm",
            )
            parsed = self._parse_torque_nm(value or "")
            if parsed:
                specs["torque_nm"] = parsed

        if not specs.get("horsepower_hp"):
            value = self._regex_value(
                text_norm,
                r"(?:ma luc|horsepower|power)\s*:?\s*(.+?)(?=\n|$)",
            )
            parsed = self._parse_power_hp(value or "")
            if parsed:
                specs["horsepower_hp"] = parsed

        if not specs.get("seat_height_mm"):
            value = self._regex_value(
                text_norm,
                r"(?:chieu cao yen|seat height)[^\n]*\s*:?\s*([\d.,]+)\s*mm",
            )
            parsed = self._parse_length_mm(value or "")
            if parsed:
                specs["seat_height_mm"] = parsed

        if not specs.get("weight_kg"):
            value = self._regex_value(
                text_norm,
                r"(?:tai trong trong tinh trang hoat dong binh thuong|weight as shipped|running order|wet weight|curb weight|kerb weight)\s*:?\s*([\d.,]+)\s*kg",
            )
            parsed = self._parse_weight_kg(value or "")
            if parsed:
                specs["weight_kg"] = parsed

        return specs

    def _extract_label_value_pairs(self, lines):
        pairs = []
        known = sorted(self._known_spec_labels(), key=len, reverse=True)

        for i, line in enumerate(lines[:-1]):
            label_norm = self._normalize_label(line)
            if any(label_norm == item or label_norm.startswith(item) for item in known):
                value = lines[i + 1]
                if value and not self._is_heading(value):
                    pairs.append((line, value))

        return pairs

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)

        if not value_clean:
            return

        if any(token in label_norm for token in ["vong phut", "rpm"]):
            return

        if self._label_matches(label_norm, ["dung tich binh xang", "dung tich nhien lieu", "fuel capacity", "fuel tank capacity"]):
            parsed = self._parse_fuel_liter(value_clean)
            if parsed:
                specs["tank_liter"] = parsed
            return

        if self._label_matches(label_norm, ["dung tich xi lanh", "do dich chuyen", "displacement"]):
            parsed = self._parse_displacement_cc(value_clean)
            if parsed:
                specs["displacement_cc"] = parsed
            return

        if self._label_matches(label_norm, ["mo men xoan cua dong co", "mo men xoan", "torque"]):
            parsed = self._parse_torque_nm(value_clean)
            if parsed:
                specs["torque_nm"] = parsed
            return

        if self._label_matches(label_norm, ["ma luc", "horsepower", "power"]):
            parsed = self._parse_power_hp(value_clean)
            if parsed:
                specs["horsepower_hp"] = parsed
            return

        if self._label_matches(label_norm, ["chieu cao yen", "seat height"]):
            parsed = self._parse_length_mm(value_clean)
            if parsed:
                specs["seat_height_mm"] = parsed
            return

        if self._label_matches(label_norm, ["tai trong trong tinh trang hoat dong binh thuong", "wet weight", "curb weight", "kerb weight", "running order"]):
            parsed = self._parse_weight_kg(value_clean)
            if parsed:
                specs["weight_kg"] = parsed
            return

    def _known_spec_labels(self):
        return [
            "dung tich binh xang",
            "dung tich nhien lieu",
            "fuel capacity",
            "fuel tank capacity",
            "dung tich xi lanh",
            "do dich chuyen",
            "displacement",
            "mo men xoan cua dong co",
            "mo men xoan",
            "torque",
            "ma luc",
            "horsepower",
            "power",
            "chieu cao yen",
            "seat height",
            "tai trong trong tinh trang hoat dong binh thuong",
            "wet weight",
            "curb weight",
            "kerb weight",
            "running order",
        ]

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one("meta[property='og:image']")
            or soup.select_one("img[src*='motorcycles']")
            or soup.select_one("img[src]")
        )

        if not img:
            return None

        src = img.get("content") or img.get("src") or img.get("data-src")
        return self._absolute_dealer_url(src) if src else None

    def _scrape_colors(self, soup):
        colors = []
        text = soup.get_text("\n", strip=True)

        candidates = [
            "Vivid Black",
            "Billiard Gray",
            "Whiskey Fire",
            "Blue Burst",
            "Brilliant Red",
            "Black",
            "Gray",
            "Grey",
            "White",
            "Red",
            "Blue",
        ]

        for color in candidates:
            if re.search(rf"\b{re.escape(color)}\b", text, flags=re.I):
                if color not in colors:
                    colors.append(color)

        return colors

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
        value_norm = self._strip_accents(value.lower())
        value_norm = (
            value_norm
            .replace(",", ".")
            .replace("cm³", "cm3")
            .replace("㎤", "cm3")
        )
        value_norm = re.sub(r"cm\s*3\b", "cm3", value_norm)
        value_norm = re.sub(r"cm\s*\^\s*\{?\s*3\s*\}?", "cm3", value_norm)

        match = re.search(r"(\d{2,5}(?:\.\d+)?)\s*(?:cc|cm3)\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        if re.fullmatch(r"\d{2,5}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _parse_torque_nm(self, value: str):
        value_norm = self._strip_accents(value.lower()).replace(",", ".")

        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:n\s*\.?\s*m|nm)\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        return None

    def _parse_power_hp(self, value: str):
        value_norm = self._strip_accents(value.lower()).replace(",", ".")

        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hp|ma luc|bhp|ps)\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        kw = re.search(r"(\d+(?:\.\d+)?)\s*kw\b", value_norm)
        if kw:
            return round(float(kw.group(1)) * 1.34102, 1)

        if re.fullmatch(r"\d+(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _parse_length_mm(self, value: str):
        value_norm = value.lower().replace(",", ".")
        match = re.search(r"(\d{2,4}(?:\.\d+)?)\s*mm\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        if re.fullmatch(r"\d{2,4}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _parse_weight_kg(self, value: str):
        value_norm = value.lower().replace(",", ".")
        match = re.search(r"(\d{2,4}(?:\.\d+)?)\s*kg\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        if re.fullmatch(r"\d{2,4}(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _parse_fuel_liter(self, value: str):
        value_norm = value.lower().replace(",", ".")
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:l|lit|liter|litre)\b", value_norm)
        if match:
            return self._number_to_int_or_float(match.group(1))

        if re.fullmatch(r"\d+(?:\.\d+)?", value_norm.strip()):
            return self._number_to_int_or_float(value_norm.strip())

        return None

    def _find_hd_link_for_name(self, soup, model_name: str):
        target = self._model_key(model_name)

        for link in soup.select("a[href]"):
            text = clean_text(link.get_text(" ", strip=True))
            if self._model_key(text) == target:
                return self._absolute_hd_url(link.get("href", ""))

        return None

    def _looks_like_model_name(self, text: str):
        key = self._model_key(text)
        return any(
            token in key
            for token in [
                "streetbob",
                "lowrider",
                "heritageclassic",
                "fatboy",
                "breakout",
                "streetglide",
                "roadglide",
                "roadkingspecial",
                "nightster",
                "sportsters",
                "panamerica",
                "cvo",
            ]
        )

    def _detect_category(self, model_name: str, url: str = ""):
        target = self._strip_accents(f"{model_name} {url}".lower())

        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(keyword in target for keyword in keywords):
                return category

        return "other"

    def _missing_spec_fields(self, record: dict):
        return [field for field in self.SPEC_FIELDS if record.get(field) in (None, "")]

    def _label_matches(self, label_norm: str, candidates: list[str]):
        return any(candidate in label_norm for candidate in candidates)

    def _is_heading(self, text: str):
        norm = self._normalize_label(text)
        return norm in {
            "kich thuoc",
            "dong co",
            "hieu suat",
            "he thong truyen dong",
            "khung suon",
            "dien",
            "tuy chon mau sac",
            "specifications",
        }

    def _model_key(self, text: str):
        text = self._normalize_model_name(text or "")
        text = self._strip_accents(text.lower())
        text = text.replace("™", "").replace("®", "")
        text = re.sub(r"\b202[0-9]\b", "", text)
        return re.sub(r"[^a-z0-9]+", "", text)

    def _slug_to_key(self, slug: str):
        return self._model_key(slug.replace("-", " "))

    def _slugify(self, text: str):
        text = self._strip_accents(text.lower())
        return re.sub(r"[^a-z0-9]+", "-", text).strip("-")

    def _dealer_slug(self, url: str):
        return urlparse(url).path.strip("/").split("/")[-1].lower()

    def _dealer_group_id(self, url: str):
        parts = [part for part in urlparse(url).path.strip("/").split("/") if part]
        try:
            index = parts.index("motorcycles")
            return parts[index + 1]
        except Exception:
            return None

    def _dealer_slug_to_hd_slug(self, slug: str):
        if slug in self.DEALER_SLUG_MAP:
            return self.DEALER_SLUG_MAP[slug][1]
        return self._slugify(slug)

    def _model_name_from_slug(self, slug: str):
        if slug in self.DEALER_SLUG_MAP:
            return self.DEALER_SLUG_MAP[slug][0]

        slug = re.sub(r"^202[0-9]", "", slug)
        return clean_text(slug.replace("-", " ").title())

    def _hd_slug_from_url_path(self, url_path: str):
        if not url_path:
            return None

        path = urlparse(url_path).path
        slug = path.strip("/").split("/")[-1]
        return slug.replace(".html", "").lower() if slug else None

    def _normalize_model_name(self, name: str):
        name = html.unescape(clean_text(name or ""))
        name = name.replace("™", "").replace("®", "")
        name = re.sub(r"\s+", " ", name).strip()
        name = re.sub(r"^202[0-9]\s+", "", name)

        replacements = {
            "CVO Road Glide St": "CVO Road Glide ST",
            "CVO Road Glide ST": "CVO Road Glide ST",
            "CVO Street Glide St": "CVO Street Glide ST",
            "Pan America 1250 St": "Pan America 1250 ST",
            "Low Rider St": "Low Rider ST",
            "Low Rider S": "Low Rider S",
            "Sportster S": "Sportster S",
        }

        return replacements.get(name, name)

    def _normalize_label(self, label: str):
        label = clean_text(label or "").lower()
        label = self._strip_accents(label)
        label = label.replace("&", "and")
        label = re.sub(r"[^a-z0-9\s]", " ", label)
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

    def _number_to_int_or_float(self, raw):
        if raw is None:
            return None

        value_text = str(raw).strip().replace(",", ".")

        if re.fullmatch(r"\d{1,3}\.\d{3}", value_text):
            value_text = value_text.replace(".", "")

        try:
            value = float(value_text)
        except ValueError:
            return None

        return int(value) if value.is_integer() else value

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

    def _absolute_dealer_url(self, href: str):
        if not href:
            return None

        if href.startswith("//"):
            return "https:" + href

        return href if href.startswith("http") else urljoin(DEALER_BASE, href)

    def _absolute_hd_url(self, href: str):
        if not href:
            return None

        if href.startswith("//"):
            return "https:" + href

        if href.startswith("http"):
            return href

        if href.startswith("/motorcycles/"):
            return urljoin(HD_BASE, "/vn/vi" + href)

        return urljoin(HD_BASE, href)

    def _normalize_url(self, url: str):
        if not url:
            return None

        parsed = urlparse(url)
        path = re.sub(r"/+", "/", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _year_from_hd_url(self, url: str):
        match = re.search(r"/motorcycles/(20\d{2})/", url)
        return match.group(1) if match else "latest"
