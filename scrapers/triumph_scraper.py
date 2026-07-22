from urllib.parse import urljoin
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text, extract_numbers
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)
BASE = "https://www.triumph-motorcycles.com.vn"


class TriumphScraper(BaseScraper):
    brand    = "triumph"
    base_url = BRAND_URLS["triumph"]

    SPEC_KEYWORDS = {
        "tank_liter"      : ["dung tích bình xăng", "dung tích bình"],
        "displacement_cc" : ["dung tích"],
        "horsepower_hp"   : ["công suất cực đại", "công suất tối đa"],
        "torque_nm"       : ["momen xoắn cực đại", "mô-men xoắn cực đại",
                             "mô men xoắn cực đại"],
        "weight_kg"       : ["trọng lượng"],
        "seat_height_mm"  : ["chiều cao yên"],
        "cylinders"       : ["loại động cơ", "loại dộng cơ"],
    }

    CATEGORY_KEYWORDS = {
        "sport"     : ["daytona"],
        "naked"     : ["speed triple", "street triple", "trident"],
        "touring"   : ["tiger 850 sport", "tiger sport 660", "tiger sport 800"],
        "adventure" : ["tiger"],
        "cruiser"   : ["rocket", "speedmaster", "bobber"],
        "scrambler" : ["scrambler"],
        "classic"   : ["bonneville", "speed twin", "speed 400", "thruxton"],
    }

    CATEGORY_URL_PATTERNS = ["-range", "-cate"]

    # Đúng tham số cats= lấy từ HTML thực (không phải ?category= như cũ)
    EXTRA_PAGES = [
        "/mo-to?page=0&cats=896&price=&sort=",   # Adventure  (Tiger series)
        "/mo-to?page=0&cats=897&price=&sort=",   # Modern Classics
        "/mo-to?page=0&cats=892&price=&sort=",   # Roadster
        "/mo-to?page=0&cats=1017&price=&sort=",  # Sport
        "/mo-to?page=0&cats=1002&price=&sort=",  # Rocket 3
    ]

    FALLBACK_MODEL_URLS = [
        "/bonneville-t120",
        "/bonneville-t120-black",
        "/speed-twin-1200",
        "/tiger-900-gt",
        "/tiger-1200-gt-pro",
        "/tiger-1200-gt-explorer",
        "/tiger-1200-rally-pro",
        "/tiger-1200-rally-explorer",
    ]

    # ─── PUBLIC ENTRY POINT ───────────────────────────────────────

    def scrape(self) -> list[dict]:
        data      = []
        seen_urls = set()

        pages_to_scrape = [self.base_url] + [BASE + p for p in self.EXTRA_PAGES]
        for page_url in pages_to_scrape:
            self._scrape_listing_page(page_url, data, seen_urls)

        logger.info(f"[triumph] Fallback: trying {len(self.FALLBACK_MODEL_URLS)} direct URLs…")
        for path in self.FALLBACK_MODEL_URLS:
            self._scrape_model_direct(path, data, seen_urls)

        logger.info(f"[triumph] Total: {len(data)} models")
        return data

    # ─── LISTING PAGE ─────────────────────────────────────────────

    def _scrape_listing_page(self, url: str, data: list, seen_urls: set):
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[triumph] Cannot fetch {url}: {e}")
            return

        cards = soup.select("a[href]")
        cards = [c for c in cards if c.select_one("h2.item__txt_1")]
        logger.info(f"[triumph] Found {len(cards)} cards on {url}")

        for card in cards:
            record = self.empty_record()

            name_el = card.select_one("h2.item__txt_1")
            record["model_name"] = clean_text(name_el.get_text()) if name_el else ""
            if not record["model_name"]:
                continue

            price_el = card.select_one("div.item__txt_2")
            if price_el:
                raw   = re.sub(r"[^\d.]", "", price_el.get_text(strip=True)).replace(".", "")
                price = float(raw) if raw else None
                record["price_vnd"] = price if price and 50_000_000 <= price <= 5_000_000_000 else None

            href       = card.get("href", "")
            detail_url = href if href.startswith("http") else urljoin(BASE + "/", href)

            if any(p in detail_url.lower() for p in self.CATEGORY_URL_PATTERNS):
                logger.info(f"  [skip category] {record['model_name']}")
                continue

            if detail_url in seen_urls:
                continue
            seen_urls.add(detail_url)

            record["source_url"]   = detail_url
            record["availability"] = "available"
            record["category"]     = self._detect_category(record["model_name"])

            specs = self._scrape_specs(detail_url)
            record.update(specs)

            if not record.get("displacement_cc") and not record.get("horsepower_hp"):
                logger.info(f"  [skip no specs] {record['model_name']}")
                continue

            logger.info(f"  → {record['model_name']:35s} | {record['price_vnd']} | {record['category']}")
            data.append(record)

    # ─── DIRECT MODEL PAGE (fallback) ─────────────────────────────

    def _scrape_model_direct(self, path: str, data: list, seen_urls: set):
        """
        Scrape detail page trực tiếp.
        Selectors đúng sau khi phân tích HTML thực:
          h1.title_h1    → tên xe sạch trong product section
          span.price__txt2 → giá đúng trong product section
        (h1.hidden và div.item__txt_2 thuộc mega-menu — sai)
        """
        url = BASE + path
        if url in seen_urls:
            return

        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
            record = self.empty_record()

            name_el = soup.select_one("h1.title_h1")
            if name_el:
                record["model_name"] = clean_text(name_el.get_text())
            if not record["model_name"]:
                slug = path.strip("/").split("/")[-1]
                record["model_name"] = slug.replace("-", " ").upper()

            price_el = soup.select_one("span.price__txt2")
            if price_el:
                raw   = re.sub(r"[^\d.]", "", price_el.get_text(strip=True)).replace(".", "")
                price = float(raw) if raw else None
                record["price_vnd"] = price if price and 50_000_000 <= price <= 5_000_000_000 else None

            seen_urls.add(url)
            record["source_url"]   = url
            record["availability"] = "available"
            record["category"]     = self._detect_category(record["model_name"])

            specs = self._parse_specs_from_soup(soup, url)
            record.update(specs)

            if not record.get("displacement_cc") and not record.get("horsepower_hp"):
                logger.info(f"  [skip no specs - direct] {record['model_name']}")
                return

            logger.info(f"  [direct] → {record['model_name']:35s} | {record['price_vnd']} | {record['category']}")
            data.append(record)

        except Exception as e:
            logger.warning(f"[triumph] Direct scrape failed {path}: {e}")

    # ─── SPEC PARSING ─────────────────────────────────────────────

    def _scrape_specs(self, url: str) -> dict:
        specs = {}
        try:
            resp  = self.get(url)
            soup  = make_soup(resp.text)
            specs = self._parse_specs_from_soup(soup, url)
        except Exception as e:
            logger.warning(f"[triumph] Spec scrape failed {url}: {e}")
        return specs

    def _parse_specs_from_soup(self, soup, url: str) -> dict:
        specs = {}
        rows  = soup.select("table tr")
        logger.info(f"    [spec] {len(rows)} rows | {url.rstrip('/').split('/')[-1]}")
        for row in rows:
            cells = row.select("td")
            if len(cells) < 2:
                continue
            label = cells[0].get_text(strip=True).lower()
            value = cells[1].get_text(strip=True)
            self._parse_spec_row(label, value, specs)
        return specs

    def _parse_spec_row(self, label: str, value: str, specs: dict):
        for field, keywords in self.SPEC_KEYWORDS.items():
            if any(kw in label for kw in keywords):

                # ── Cylinders ────────────────────────────────────
                if field == "cylinders":
                    val_lower = value.lower()

                    # Pattern 1: "2 xy lanh", "3 xi-lanh"
                    # \b([1-6]) giới hạn 1 chữ số để tránh match số như "270° xy lanh"
                    m = re.search(r"\b([1-6])\s*x[yi].?lanh", val_lower)
                    if m:
                        specs[field] = int(m.group(1))

                    # Pattern 2: "xi lanh đơn" → 1
                    elif re.search(r"x[yi].?lanh\s*đ[oơ]n|đ[oơ]n[,\s]+x[yi].?lanh", val_lower):
                        specs[field] = 1

                    # Pattern 3: "xy lanh đôi" → 2 (T120...)
                    elif re.search(r"x[yi].?lanh\s*đôi|đôi[,\s]+x[yi].?lanh", val_lower):
                        specs[field] = 2

                    # Pattern 4: "xy lanh song song" (không có số) → 2 (T120 Black...)
                    elif re.search(r"song\s*song", val_lower) and re.search(r"x[yi].?lanh", val_lower):
                        specs[field] = 2

                    else:
                        specs[field] = None

                # ── Horsepower ───────────────────────────────────
                elif field == "horsepower_hp":
                    val_lower = value.lower()
                    ps_match  = re.search(r"(\d+(?:[.,]\d+)?)\s*ps", val_lower)
                    if ps_match:
                        specs[field] = extract_numbers(ps_match.group(1))
                    elif re.search(r"\d+.*\bhp\b|\bhp\b.*\d+", val_lower):
                        specs[field] = extract_numbers(value)   # đã là HP, không nhân 1.341
                    else:
                        kw_val = extract_numbers(value)
                        specs[field] = round(kw_val * 1.341) if kw_val and kw_val <= 200 else kw_val

                # ── Displacement ─────────────────────────────────
                elif field == "displacement_cc":
                    if "nhớt" in label:    # bỏ qua dung tích nhớt
                        break
                    val_clean = value.lower().replace(",", ".")
                    if "cc" in val_clean:
                        specs[field] = extract_numbers(val_clean)
                    else:
                        val = extract_numbers(val_clean)
                        if val and 50 < val < 3000:
                            specs[field] = val

                # ── Torque ───────────────────────────────────────
                elif field == "torque_nm":
                    # Fix: "59 ft lb / 80Nm" → extract_numbers() trả 59 (sai)
                    # Ưu tiên parse giá trị Nm cụ thể
                    nm_match = re.search(r"(\d+(?:[.,]\d+)?)\s*nm", value.lower())
                    if nm_match:
                        specs[field] = extract_numbers(nm_match.group(1))
                    else:
                        specs[field] = extract_numbers(value)

                # ── Weight ───────────────────────────────────────
                elif field == "weight_kg":
                    val = extract_numbers(value)
                    specs[field] = val if val and val > 50 else None

                # ── Seat height ──────────────────────────────────
                elif field == "seat_height_mm":
                    # "31.10 in (790 mm)" → lấy giá trị mm trong ngoặc
                    mm_match = re.search(r"\((\d+)\s*mm\)", value.lower())
                    if mm_match:
                        specs[field] = float(mm_match.group(1))
                    else:
                        val = extract_numbers(value)
                        specs[field] = val if val and val > 500 else None

                else:
                    specs[field] = extract_numbers(value)
                break

    def _detect_category(self, name: str) -> str:
        name_lower = name.lower()
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            if any(kw in name_lower for kw in keywords):
                return category
        return "other"