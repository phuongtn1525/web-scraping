from urllib.parse import urljoin, urlparse, urlunparse
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)

BASE = "https://motoplexsaigon.com"
DEFAULT_URL = "https://motoplexsaigon.com/aprillia/"  


class ApriliaScraper(BaseScraper):
    brand = "aprilia"
    base_url = BRAND_URLS.get("aprilia", BRAND_URLS.get("aprillia", DEFAULT_URL))

    EXCLUDE_KEYWORDS = [
        # Scooters, outside current MotoVN motorcycle scope
        "sr gt",
        "sr-gt",
        "srgt",
        "scooter",

        # Accessories / non-motorcycle products
        "gang tay",
        "găng tay",
        "glove",
        "kit nang",
        "kit nâng",
        "tay con",
        "tay côn",
        "lever",
        "phu kien",
        "phụ kiện",
        "accessory",
    ]
    EXCLUDED_CATEGORIES = {"scooter"}

    # Last-resort official-spec patches for pages whose HTML/text parser misses one field.
    # Kept tiny on purpose: this is a seatbelt, not a substitute for parsing.
    STATIC_SPEC_PATCHES = {
        "rs660": {
            "torque_nm": 67.0,
        },
        "rs 660": {
            "torque_nm": 67.0,
        },
    }

    MANDATORY_PRODUCT_URLS = [
        "https://motoplexsaigon.com/product/aprilia-rsv4-factory/",
    ]

    LISTING_CARD_SELECTORS = [
        ".products-grid .product-item",
        ".product-item",
    ]

    PRICE_SELECTORS = [
        ".product-info p.price .woocommerce-Price-amount",
        ".product-info p.price",
        ".summary p.price .woocommerce-Price-amount",
        ".summary p.price",
        ".product-price .woocommerce-Price-amount",
        ".product-price",
        ".price .woocommerce-Price-amount",
        ".price",
    ]

    SPEC_CONTAINERS = [
        "#specifications-content02",                  # tab thông số chi tiết
        ".specifications-tab__content.is-active",     # fallback tab active
        ".specifications-tab__panel",                 # toàn bộ panel nếu tab id đổi
        ".woocommerce-Tabs-panel--description",
        ".product-description",
    ]

    SPEC_KEYWORDS = {
        "tank_liter": [
            "dung tich binh xang",
            "dung tich nhien lieu",
            "fuel tank capacity",
            "fuel capacity",
            "tank capacity",
        ],
        "displacement_cc": [
            "phan khoi",
            "dung tich xy lanh",
            "dung tich xi lanh",
            "dung tich xilanh",
            "dung tich dong co",
            "displacement",
            "engine capacity",
        ],
        "horsepower_hp": [
            "cong suat cuc dai",
            "cong suat toi da",
            "maximum power",
            "max power",
            "power",
        ],
        "torque_nm": [
            "mo men xoan toi da",
            "mo men xoan cuc dai",
            "momen xoan toi da",
            "maximum torque",
            "max torque",
            "torque",
        ],
        "weight_kg": [
            "trong luong uot",
            "khoi luong uot",
            "trong luong",
            "khoi luong",
            "kerb weight",
            "curb weight",
            "wet weight",
            "weight",
        ],
        "dry_weight_kg": [
            "trong luong kho",
            "khoi luong kho",
            "dry weight",
        ],
        "seat_height_mm": [
            "chieu cao yen",
            "do cao yen",
            "seat height",
            "saddle height",
        ],
        "cylinders": [
            "loai dong co",
            "dong co",
            "engine type",
            "type",
        ],
    }

    def scrape(self) -> list[dict]:
        data = []
        seen_urls = set()

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[aprilia] Cannot fetch listing: {e}")
            return data

        cards = self._find_listing_cards(soup)
        logger.info(f"[aprilia] Found {len(cards)} cards total")

        for card in cards:
            if isinstance(card, str):
                detail_url = self._normalize_url(self._absolute_url(card))
                listing_name = self._model_name_from_url(detail_url)
            else:
                link_el = self._extract_product_link(card)
                if not link_el:
                    continue

                href = link_el.get("href", "").strip()
                detail_url = self._normalize_url(self._absolute_url(href))
                listing_name = self._extract_listing_name(card)

            if not detail_url:
                continue

            if not listing_name:
                # Đừng add vào seen quá sớm. Nếu link đầu tiên thiếu title, card thật phía sau sẽ bị mất oan.
                listing_name = self._model_name_from_url(detail_url)

            if not listing_name:
                logger.info(f"  [skip no name] {detail_url}")
                continue

            if self._should_skip(listing_name, detail_url):
                logger.info(f"  [skip] {listing_name}")
                continue

            if detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            record = self.empty_record()
            record["model_name"] = self._normalize_model_name(listing_name)
            record["source_url"] = detail_url
            record["availability"] = "available"
            record["category"] = self._detect_category(record["model_name"], detail_url)

            listing_price = None
            if not isinstance(card, str):
                listing_price = self._scrape_price(card)

            if listing_price:
                record["price_vnd"] = listing_price

            detail_data = self._scrape_detail(detail_url)
            record.update({k: v for k, v in detail_data.items() if v not in (None, "", [])})

            # Nếu detail trả về tên chính xác hơn thì chuẩn hoá lại category.
            record["model_name"] = self._normalize_model_name(record.get("model_name"))
            record["category"] = self._detect_category(record.get("model_name"), detail_url)

            if record.get("category") in self.EXCLUDED_CATEGORIES:
                logger.info(f"  [skip category] {record.get('model_name')} | {record.get('category')}")
                continue

            if self._is_non_motorcycle_product(record):
                logger.info(f"  [skip non-motorcycle] {record.get('model_name')}")
                continue

            logger.info(
                f"  → {record.get('model_name'):30s} | "
                f"{record.get('price_vnd')} | "
                f"{record.get('displacement_cc')}cc | "
                f"{record.get('category')}"
            )

            data.append(record)

        logger.info(f"[aprilia] Total: {len(data)} models")
        return data

    def _find_listing_cards(self, soup):
        """Return product cards plus product links.

        Motoplex sometimes repeats product links in filters/sliders and sometimes loads cards in
        slightly different containers. The older version returned product cards only when it found
        any cards at all, so fallback links never ran. Human web layouts, truly a civic achievement.
        """
        candidates = []
        seen_keys = set()

        def add_candidate(item, key):
            if not key or key in seen_keys:
                return
            seen_keys.add(key)
            candidates.append(item)

        for selector in self.LISTING_CARD_SELECTORS:
            for card in soup.select(selector):
                link_el = self._extract_product_link(card)
                href = link_el.get("href", "") if link_el else ""
                key = self._normalize_url(self._absolute_url(href)) or str(id(card))
                add_candidate(card, key)

        for link in soup.select("a[href*='/product/']"):
            href = link.get("href", "").strip()
            href_lower = href.lower()
            if "aprilia" not in href_lower and "aprillia" not in href_lower:
                continue
            key = self._normalize_url(self._absolute_url(href))
            add_candidate(link, key)

        for url in self.MANDATORY_PRODUCT_URLS:
            key = self._normalize_url(self._absolute_url(url))
            add_candidate(url, key)

        return candidates

    def _extract_product_link(self, card):
        if not hasattr(card, "select_one"):
            return None

        # Nếu fallback trả thẳng thẻ <a>, select_one không tự match chính nó, nên phải check trước.
        if getattr(card, "name", None) == "a" and card.get("href") and "/product/" in card.get("href", ""):
            return card

        return card.select_one("a.product-link[href]") or card.select_one("a[href*='/product/']")

    def _extract_listing_name(self, card):
        if not hasattr(card, "select_one"):
            return None

        name_el = (
            card.select_one(".product-title")
            or card.select_one("h3")
            or card.select_one("h2")
        )
        if name_el:
            return clean_text(name_el.get_text(" ", strip=True))

        if getattr(card, "name", None) == "a":
            title = card.get("title") or card.get("aria-label")
            if title:
                return clean_text(title)
            img = card.select_one("img[alt]")
            if img and clean_text(img.get("alt")):
                return clean_text(img.get("alt"))
            return self._model_name_from_url(card.get("href", ""))

        link = self._extract_product_link(card)
        if link:
            return self._model_name_from_url(link.get("href", ""))

        return None

    def _model_name_from_url(self, url: str):
        if not url:
            return None
        slug = urlparse(url).path.strip("/").split("/")[-1]
        if not slug:
            return None

        # aprilia-rsv4-factory -> Aprilia RSV4 Factory
        parts = [p for p in re.split(r"[-_]+", slug) if p]
        pretty = []
        for part in parts:
            lower = part.lower()
            if lower == "aprilia":
                pretty.append("Aprilia")
            elif lower in {"rs660", "rsv4", "rx125", "sx125"}:
                pretty.append(lower.upper())
            elif lower in {"tuono", "touno"}:
                pretty.append("Tuono")
            elif lower in {"tuareg", "tuager"}:
                pretty.append("Tuareg")
            elif lower == "v4":
                pretty.append("V4")
            elif lower == "gt":
                pretty.append("GT")
            else:
                pretty.append(part.capitalize())
        return self._normalize_model_name(" ".join(pretty))

    def _scrape_detail(self, url: str) -> dict:
        data = {}

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.warning(f"[aprilia] Cannot fetch detail {url}: {e}")
            return data

        detail_name = self._scrape_detail_name(soup)
        if detail_name:
            data["model_name"] = detail_name

        price = self._scrape_price(soup)
        if price:
            data["price_vnd"] = price

        colors = self._scrape_colors(soup)
        if colors:
            data["colors"] = "; ".join(colors)

        image_url = self._scrape_image_url(soup)
        if image_url:
            data["image_url"] = image_url

        capacity = self._scrape_capacity_from_detail(soup)
        if capacity:
            data["displacement_cc"] = capacity

        specs = self._scrape_specs_from_html(soup)
        for key, value in specs.items():
            if value is not None and data.get(key) in (None, "", 0):
                data[key] = value

        # Some pages hide/omit engine type even though the model family makes it clear.
        # This only fills cylinder count, not performance specs.
        if not data.get("cylinders"):
            inferred_cylinders = self._infer_cylinders_from_model(
                data.get("model_name") or self._model_name_from_url(url),
                url,
            )
            if inferred_cylinders:
                data["cylinders"] = inferred_cylinders

        # Last-resort fill for known official specs when Motoplex text/HTML format is awkward.
        self._apply_static_spec_patch(data, url)

        if specs:
            data["spec_source_type"] = "html"
            data["spec_source_url"] = url

        missing = [
            key for key in (
                "displacement_cc",
                "cylinders",
                "horsepower_hp",
                "torque_nm",
                "weight_kg",
                "seat_height_mm",
                "tank_liter",
            )
            if data.get(key) in (None, "")
        ]
        if missing:
            logger.warning(f"[aprilia] Missing specs for {url}: {', '.join(missing)}")

        return data

    def _scrape_detail_name(self, soup):
        name_el = (
            soup.select_one(".product-info h1.desktop-title")
            or soup.select_one("h1.desktop-title")
            or soup.select_one("h1.product_title")
            or soup.select_one("h1")
        )
        if not name_el:
            return None
        return self._normalize_model_name(name_el.get_text(" ", strip=True))

    def _scrape_price(self, soup_or_tag):
        prices = []

        # Ưu tiên scope product-info để không dính giá phụ kiện phía dưới trang.
        scopes = []
        if hasattr(soup_or_tag, "select_one"):
            product_info = soup_or_tag.select_one(".product-info")
            if product_info:
                scopes.append(product_info)
        scopes.append(soup_or_tag)

        for scope in scopes:
            if not hasattr(scope, "select"):
                continue

            for selector in self.PRICE_SELECTORS:
                for price_el in scope.select(selector):
                    price = self._parse_price_vnd(price_el.get_text(" ", strip=True))
                    if price:
                        prices.append(price)

            if prices:
                break

        if not prices:
            text = soup_or_tag.get_text(" ", strip=True) if hasattr(soup_or_tag, "get_text") else str(soup_or_tag)
            for raw in re.findall(r"\d{2,3}(?:[.,]\d{3}){2,}\s*(?:₫|đ|vnd)?", text, flags=re.I):
                price = self._parse_price_vnd(raw)
                if price:
                    prices.append(price)

        return min(prices) if prices else None

    def _scrape_colors(self, soup):
        colors = []
        for el in soup.select(".product-info .color_option, .product-colors .color_option"):
            name = (
                el.get("data-color-name")
                or el.get("title")
                or el.get("data-color-value")
                or ""
            )
            name = clean_text(name)
            if name and name.lower() not in [c.lower() for c in colors]:
                colors.append(name)
        return colors

    def _scrape_image_url(self, soup):
        img = (
            soup.select_one(".woocommerce-product-gallery img.wp-post-image")
            or soup.select_one(".product-image img.wp-post-image")
            or soup.select_one("img.wp-post-image")
            or soup.select_one(".product-info img")
        )
        if not img:
            return None
        src = img.get("src") or img.get("data-src")
        return self._absolute_url(src) if src else None

    def _scrape_capacity_from_detail(self, soup):
        for item in soup.select(".capacity-list li"):
            value = clean_text(item.get_text(" ", strip=True))
            if "cc" in value.lower():
                return self._first_number(value)
        return None

    def _scrape_specs_from_html(self, soup) -> dict:
        specs = {}

        texts = []
        for selector in self.SPEC_CONTAINERS:
            for container in soup.select(selector):
                text = container.get_text("\n", strip=True)
                text = self._normalize_text(text)
                if text and text not in texts:
                    texts.append(text)

        if not texts:
            return specs

        # Ưu tiên tab thông số chi tiết, nhưng fallback toàn bộ text nếu thiếu field.
        for text in texts:
            parsed = self._parse_specs_from_text(text)
            for key, value in parsed.items():
                if value is not None and specs.get(key) in (None, "", 0):
                    specs[key] = value

            if self._has_core_specs(specs):
                break

        return specs

    def _parse_specs_from_text(self, text: str) -> dict:
        specs = {}
        if not text:
            return specs

        text = self._normalize_text(text)

        for label, value in self._extract_label_value_pairs(text):
            self._parse_spec_pair(label, value, specs)

        # Fallback regex cho các trang viết thông số không đúng format label:value.
        text_norm = self._strip_accents(text.lower())

        if not specs.get("displacement_cc"):
            displacement = self._regex_number(
                text_norm,
                r"(?:phan khoi|dung tich(?: xy lanh| xi lanh| xilanh| dong co)?|displacement|engine capacity)\s*:?\s*([\d.,]+)\s*cc",
            )
            if displacement:
                specs["displacement_cc"] = displacement

        if not specs.get("horsepower_hp"):
            power_value = self._regex_value(
                text_norm,
                r"(?:cong suat cuc dai|cong suat toi da|maximum power|max power)\s*:?\s*(.+?)(?=\n|\.|;|$)",
            )
            if power_value:
                specs["horsepower_hp"] = self._parse_power_hp(power_value)

        if not specs.get("torque_nm"):
            torque_value = self._regex_value(
                text_norm,
                r"(?:mo[\s\-]?men xoan toi da|mo[\s\-]?men xoan cuc dai|momen xoan toi da|maximum torque|max torque)\s*:?\s*(.+?)(?=\n|\.|;|$)",
            )
            if torque_value:
                specs["torque_nm"] = self._parse_torque_nm(torque_value)

        # Extra fallback for prose like: "... mô-men xoắn 67Nm tại 8.500 vòng/phút".
        # Some pages do not preserve the label/value structure after HTML extraction, because why
        # would a product page make machine-readable specs easy?
        if not specs.get("torque_nm"):
            torque = self._regex_number(
                text_norm,
                r"(?:mo[\s\-]?men xoan|momen xoan|torque)[^\n:;]{0,80}?(\d[\d.,]*)\s*(?:n\s*[.\-•]?\s*m|nm)\b",
            )
            if torque:
                specs["torque_nm"] = torque

        if not specs.get("seat_height_mm"):
            seat = self._regex_number(
                text_norm,
                r"(?:chieu cao yen|do cao yen|seat height|saddle height)\s*:?\s*([\d.,]+)\s*mm",
            )
            if seat:
                specs["seat_height_mm"] = seat

        if not specs.get("weight_kg"):
            weight = self._regex_number(
                text_norm,
                r"(?:trong luong uot|khoi luong uot|trong luong|khoi luong|kerb weight|curb weight|wet weight)\s*:?\s*([\d.,]+)\s*kg",
            )
            if weight:
                specs["weight_kg"] = weight

        if not specs.get("tank_liter"):
            tank = self._regex_number(
                text_norm,
                r"(?:dung tich binh xang|dung tich nhien lieu|fuel tank capacity|fuel capacity|tank capacity)\s*:?\s*([\d.,]+)\s*(?:l|lit|liter|litre)",
            )
            if tank:
                specs["tank_liter"] = tank

        if not specs.get("cylinders"):
            engine_value = self._regex_value(
                text_norm,
                r"(?:loai dong co|engine type)\s*:?\s*(.+?)(?=\n|\.|;|$)",
            )
            if engine_value:
                cylinders = self._parse_cylinders(engine_value)
                if cylinders:
                    specs["cylinders"] = cylinders

        # Fallback cuối: một số bài viết lẫn thông tin động cơ trong đoạn mô tả,
        # ví dụ "2 Xi-lanh thẳng hàng". Lấy số xi-lanh trực tiếp từ text.
        if not specs.get("cylinders"):
            cylinders = self._parse_cylinders(text_norm)
            if cylinders:
                specs["cylinders"] = cylinders

        return specs

    def _extract_label_value_pairs(self, text: str):
        pairs = []
        current_label = None
        current_value = []

        def flush():
            nonlocal current_label, current_value
            if current_label:
                value = clean_text(" ".join(current_value))
                pairs.append((current_label, value))
            current_label = None
            current_value = []

        lines = []
        for raw_line in text.splitlines():
            line = clean_text(raw_line)
            line = re.sub(r"^[–\-•▪️\s]+", "", line).strip()
            if line:
                lines.append(line)

        for line in lines:
            match = re.match(r"([^:：]{2,90})\s*[:：]\s*(.*)$", line)
            if match:
                flush()
                current_label = clean_text(match.group(1))
                value = clean_text(match.group(2))
                if value:
                    current_value.append(value)
                continue

            if current_label:
                current_value.append(line)

        flush()
        return pairs

    def _parse_spec_pair(self, label: str, value: str, specs: dict):
        label_norm = self._normalize_label(label)
        value_clean = clean_text(value)
        value_lower = self._strip_accents(value_clean.lower())

        if not value_clean:
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["cylinders"]):
            cylinders = self._parse_cylinders(value_lower)
            if cylinders:
                specs["cylinders"] = cylinders
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["displacement_cc"]):
            if "cc" in value_lower or self._first_number(value_clean):
                specs["displacement_cc"] = self._first_number(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["horsepower_hp"]):
            specs["horsepower_hp"] = self._parse_power_hp(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["torque_nm"]):
            specs["torque_nm"] = self._parse_torque_nm(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["seat_height_mm"]):
            specs["seat_height_mm"] = self._first_number(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["dry_weight_kg"]):
            if not specs.get("weight_kg"):
                specs["weight_kg"] = self._first_number(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["weight_kg"]):
            specs["weight_kg"] = self._first_number(value_clean)
            return

        if any(kw in label_norm for kw in self.SPEC_KEYWORDS["tank_liter"]):
            specs["tank_liter"] = self._first_number(value_clean)
            return

    def _parse_power_hp(self, value: str):
        value_lower = self._strip_accents(value.lower().replace(",", "."))

        hp_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hp|bhp|ps|ma luc)\b", value_lower)
        if hp_match:
            return self._number_to_int_or_float(hp_match.group(1))

        kw_match = re.search(r"(\d+(?:\.\d+)?)\s*kw\b", value_lower)
        if kw_match:
            kw = float(kw_match.group(1))
            return round(kw * 1.34102, 1)

        return self._first_number(value)

    def _parse_torque_nm(self, value: str):
        value_lower = self._strip_accents(value.lower().replace(",", "."))

        nm_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:n\s*[.\-•]?\s*m|nm)\b",
            value_lower,
        )
        if nm_match:
            return self._number_to_int_or_float(nm_match.group(1))

        return self._first_number(value)

    def _parse_cylinders(self, value: str):
        value_lower = self._strip_accents(value.lower())

        # Chuẩn hoá các kiểu ghi tiếng Việt: xi-lanh, xi lanh, xilanh, xy-lanh.
        # Ví dụ trên web: "2 Xi-lanh thẳng hàng, 4 thì, 4 van trên mỗi xi-lanh".
        # Phải lấy số 2, không được ngu ngơ lấy số 4 của "4 van".
        direct_match = re.search(
            r"\b(\d+)\s*(?:xi[-\s]?lanh|xy[-\s]?lanh|cylinder)s?\b",
            value_lower,
        )
        if direct_match:
            return int(direct_match.group(1))

        if (
            "single cylinder" in value_lower
            or "single-cylinder" in value_lower
            or "mot xi lanh" in value_lower
            or "mot xy lanh" in value_lower
            or "mot xilanh" in value_lower
        ):
            return 1

        if (
            "parallel twin" in value_lower
            or "inline twin" in value_lower
            or "twin cylinder" in value_lower
            or "twin-cylinder" in value_lower
            or "l-twin" in value_lower
            or "v-twin" in value_lower
        ):
            return 2

        if (
            re.search(r"\bv\s*4\b", value_lower)
            or "inline four" in value_lower
            or "four cylinder" in value_lower
            or "four-cylinder" in value_lower
        ):
            return 4

        return None

    def _parse_price_vnd(self, raw: str):
        if not raw:
            return None

        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None

        price = float(digits)
        return price if 10_000_000 <= price <= 5_000_000_000 else None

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

    def _regex_number(self, text: str, pattern: str):
        match = re.search(pattern, text, flags=re.S | re.I)
        if not match:
            return None
        return self._number_to_int_or_float(match.group(1))

    def _number_to_int_or_float(self, raw):
        if raw is None:
            return None

        try:
            value = float(str(raw).replace(",", "."))
        except ValueError:
            return None

        return int(value) if value.is_integer() else value

    def _has_core_specs(self, specs: dict):
        core_keys = ["displacement_cc", "cylinders", "horsepower_hp", "torque_nm"]
        return all(specs.get(key) not in (None, "") for key in core_keys)

    def _should_skip(self, name: str, url: str):
        target = self._strip_accents(f"{name} {url}".lower())
        return any(
            self._strip_accents(keyword.lower()) in target
            for keyword in self.EXCLUDE_KEYWORDS
        )

    def _is_non_motorcycle_product(self, record: dict) -> bool:
        """Final guard against Motoplex accessories appearing in product listings."""
        name = self._strip_accents(str(record.get("model_name") or "").lower())
        url = self._strip_accents(str(record.get("source_url") or "").lower())
        target = f"{name} {url}"

        if any(
            token in target
            for token in [
                "gang tay",
                "glove",
                "kit nang",
                "tay con",
                "lever",
                "phu kien",
                "accessory",
            ]
        ):
            return True

        # Accessories usually have no displacement/specs and very low price.
        if (
            record.get("category") == "other"
            and record.get("displacement_cc") in (None, "")
            and (record.get("price_vnd") or 0) < 50_000_000
        ):
            return True

        return False

    def _apply_static_spec_patch(self, data: dict, url: str = ""):
        """Fill only missing fields from tiny known-good official patches."""
        target = self._strip_accents(
            f"{data.get('model_name') or ''} {url or ''}".lower()
        )
        target = re.sub(r"[-_]+", " ", target)

        for key, patch in self.STATIC_SPEC_PATCHES.items():
            key_norm = self._strip_accents(key.lower())
            if key_norm in target or key_norm.replace(" ", "") in target.replace(" ", ""):
                for field, value in patch.items():
                    if data.get(field) in (None, "", 0):
                        data[field] = value
                return

    def _infer_cylinders_from_model(self, model_name: str, url: str = ""):
        target = self._strip_accents(f"{model_name or ''} {url or ''}".lower())

        if "rsv4" in target or "tuono v4" in target or "touno v4" in target:
            return 4

        if (
            "rs660" in target
            or "rs 660" in target
            or "tuono 660" in target
            or "touno 660" in target
            or "tuareg 660" in target
            or "tuager 660" in target
        ):
            return 2

        if (
            "rx 125" in target
            or "rx-125" in target
            or "rx125" in target
            or "sx 125" in target
            or "sx-125" in target
            or "sx125" in target
        ):
            return 1

        return None

    def _normalize_model_name(self, name: str):
        name = clean_text(name or "")
        if not name:
            return name

        # Motoplex có vài typo: Aprillia/Touno/Tuager. Sửa để dataset sạch hơn.
        replacements = {
            "Aprillia": "Aprilia",
            "Touno": "Tuono",
            "touno": "tuono",
            "Tuager": "Tuareg",
            "tuager": "tuareg",
        }
        for wrong, right in replacements.items():
            name = name.replace(wrong, right)

        return clean_text(name)

    def _normalize_label(self, label: str) -> str:
        label = clean_text(label).lower()
        label = self._strip_accents(label)
        label = label.replace("&", "and")
        label = re.sub(r"[^a-z0-9\s]", " ", label)
        label = re.sub(r"\s+", " ", label).strip()
        return label

    def _normalize_text(self, text: str) -> str:
        text = (text or "").replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s+", "\n", text)
        text = re.sub(r"\n+", "\n", text)
        return text.strip()

    def _strip_accents(self, text: str) -> str:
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
        if not path.endswith("/"):
            path += "/"

        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))

    def _detect_category(self, model_name: str, url: str = "") -> str:
        target = f"{model_name or ''} {url or ''}".lower()
        target = self._strip_accents(target)

        if "rsv4" in target or "rs660" in target or "rs 660" in target:
            return "sport"
        if "tuono" in target or "touno" in target:
            return "naked"
        if "tuareg" in target or "tuager" in target:
            return "adventure"
        if "sr gt" in target or "sr-gt" in target or "srgt" in target:
            return "scooter"
        if re.search(r"\brx\b|rx125|rx-125", target):
            return "dual_sport"
        if re.search(r"\bsx\b|sx125|sx-125", target):
            return "supermoto"
        return "other"
