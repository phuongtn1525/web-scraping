from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)
BASE = "https://ducativietnam.com"


class DucatiScraper(BaseScraper):
    brand = "ducati"
    base_url = BRAND_URLS["ducati"]

    SKIP_SLUGS = {
        "diavel-1260-s",
        "ducati-panigale-v2-2022-phien-ban-ky-niem-20-nam-nha-vo-dich",
        "supersport",
    }

    TECH_SPECS_FALLBACK = {
        "hypermotard-950-sp": "/hypermotard-950-tech-specs",
    }

    # Một số trang tech-spec của Ducati VN render variant theo thứ tự khác nav card.
    # Hypermotard tech-spec page: RVE / SP / 950, còn nav thường là 950 / RVE / SP.
    VARIANT_ORDER_OVERRIDES = {
        "hypermotard-950-sp": [
            "hypermotard 950 rve",
            "hypermotard 950 sp",
            "hypermotard 950",
        ],
    }

    # Patch cuối cùng cho các trang Ducati VN render table quá dị.
    # Dùng đúng thông số trên /hypermotard-950-tech-specs và chỉ áp cho exact model.
    STATIC_SPEC_PATCHES = {
        "hypermotard 950": {
            "cylinders": 2,
            "weight_kg": 178.0,
            "weight_type": "dry",
            "seat_height_mm": 870.0,
            "tank_liter": 14.5,
        },
        "hypermotard 950 rve": {
            "cylinders": 2,
            "weight_kg": 178.0,
            "weight_type": "dry",
            "seat_height_mm": 870.0,
            "tank_liter": 14.5,
        },
        "hypermotard 950 sp": {
            "cylinders": 2,
            "weight_kg": 176.0,
            "weight_type": "dry",
            "seat_height_mm": 890.0,
            "tank_liter": 14.5,
        },
    }

    CATEGORY_MAP = [
        ("sport", ["panigale", "supersport"]),
        ("naked", ["monster", "hypermotard", "streetfighter"]),
        ("adventure", ["multistrada", "desertx"]),
        ("cruiser", ["diavel"]),
        ("scrambler", ["scrambler", "icon", "nightshift", "throttle"]),
    ]

    CORE_SPEC_FIELDS = [
        "displacement_cc",
        "horsepower_hp",
        "torque_nm",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
        "cylinders",
    ]

    FALLBACK_CHECK_FIELDS = [
        "displacement_cc",
        "weight_kg",
        "seat_height_mm",
        "tank_liter",
    ]

    def scrape(self) -> list[dict]:
        data, seen_urls = [], set()

        try:
            resp = self.get(self.base_url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.error(f"[ducati] Cannot fetch main page: {e}")
            return data

        url_variants = self._parse_nav(soup)
        logger.info(f"[ducati] {len(url_variants)} unique URLs")

        for url, variants in url_variants.items():
            if url in seen_urls:
                continue

            slug = url.rstrip("/").split("/")[-1]
            if slug in self.SKIP_SLUGS:
                continue
            seen_urls.add(url)

            detail_bundle = self._scrape_detail(url)
            if detail_bundle is None:
                continue

            default_detail = detail_bundle.get("default", {})
            variant_details = detail_bundle.get("variants", [])

            # Trang tech-specs riêng: merge vào field còn thiếu, không ghi đè data đã có.
            # Điểm quan trọng: nếu page chính không có variants nhưng fallback có, vẫn phải dùng fallback.
            fallback_path = self.TECH_SPECS_FALLBACK.get(slug)
            if fallback_path and self._bundle_has_missing_core(detail_bundle):
                fallback_bundle = self._scrape_detail(BASE + fallback_path)
                if fallback_bundle:
                    self._merge_missing(default_detail, fallback_bundle.get("default", {}))

                    fallback_variants = fallback_bundle.get("variants", [])
                    if fallback_variants:
                        # Đảm bảo mỗi nav variant có một dict riêng để merge fallback vào.
                        while len(variant_details) < len(variants):
                            variant_details.append({})

                        # Ưu tiên map bằng tên model vì Ducati VN hay đảo thứ tự cột specs.
                        named_fallback = self._map_fallback_variants_by_name(slug, fallback_variants)
                        if named_fallback:
                            for idx, (variant_name, *_rest) in enumerate(variants):
                                fallback_detail = named_fallback.get(self._normalize_model_name(variant_name))
                                if fallback_detail:
                                    self._merge_missing(variant_details[idx], fallback_detail)
                        else:
                            for idx, variant_detail in enumerate(variant_details):
                                fallback_detail = (
                                    fallback_variants[idx]
                                    if idx < len(fallback_variants)
                                    else fallback_bundle.get("default", {})
                                )
                                self._merge_missing(variant_detail, fallback_detail)

            for idx, (name, nav_price, nav_hp, nav_nm) in enumerate(variants):
                detail = self._select_variant_detail(idx, default_detail, variant_details)

                record = self.empty_record()
                record["model_name"] = name
                record["source_url"] = url
                record["availability"] = "available"
                record["category"] = self._detect_category(name)
                record["price_vnd"] = nav_price or "contact"

                # Specs: detail page -> variant table -> nav card fallback cho hp/Nm.
                record["displacement_cc"] = detail.get("displacement_cc")
                record["cylinders"] = detail.get("cylinders")
                record["weight_kg"] = detail.get("weight_kg")
                record["seat_height_mm"] = detail.get("seat_height_mm")
                record["tank_liter"] = detail.get("tank_liter")
                record["horsepower_hp"] = detail.get("horsepower_hp") or nav_hp
                record["torque_nm"] = detail.get("torque_nm") or nav_nm

                # Nếu CSV writer của bạn dùng fixed fieldnames, nhớ thêm weight_type vào schema.
                # Nếu không muốn đổi schema, có thể xóa dòng này.
                if detail.get("weight_type") is not None:
                    record["weight_type"] = detail.get("weight_type")

                # Patch cuối cho những model Ducati VN render specs quá khó chịu.
                # Patch này có chủ đích overwrite vài field known-wrong như Hypermotard SP seat/weight.
                self._apply_static_patch(record)

                has_data = any(record.get(f) for f in [
                    "displacement_cc", "horsepower_hp", "torque_nm",
                    "weight_kg", "cylinders",
                ])
                if not has_data:
                    logger.info(f"  [skip empty] {name}")
                    continue

                record = self._validate_record(record)

                p = record["price_vnd"]
                p_str = f"{p / 1e6:>6.0f}M" if isinstance(p, (int, float)) else "contact"
                logger.info(
                    f"  → {name:32s} | {p_str}"
                    f" | {record['displacement_cc'] or '—'}cc"
                    f" | {record['horsepower_hp'] or '—'}hp"
                )
                data.append(record)

        logger.info(f"[ducati] Total: {len(data)} models")
        return data

    def _parse_nav(self, soup) -> dict:
        url_variants = {}
        seen = set()

        # ── Ducati models ────────────────────────────────────────
        for li in soup.select("li.link"):
            if "-cursor" in " ".join(li.get("class", [])):
                continue

            sheet = li.select_one("div.model-sheet")
            if not sheet:
                continue

            a = li.select_one("a[href*='/models/']")
            if not a:
                continue

            href = a.get("href", "")
            url = self._fix_url(href)
            slug = url.split("/models/")[-1].rstrip("/")
            if slug in self.SKIP_SLUGS:
                continue

            title_el = sheet.select_one("div.wrap > div.title")
            name = clean_text(title_el.get_text()) if title_el else clean_text(a.get_text())
            if not name or (url, name.lower()) in seen:
                continue
            seen.add((url, name.lower()))

            price_el = sheet.select_one("div.price strong")
            price = self._parse_price(price_el.get_text(strip=True)) if price_el else None

            hp = nm = None
            for cell in sheet.select("ul.table li.cell"):
                s = cell.select_one("strong")
                sp = cell.select_one("span")
                if not s or not sp:
                    continue

                lbl = sp.get_text(strip=True).lower()
                val = s.get_text(strip=True)
                if "công suất" in lbl:
                    hp = self._parse_hp(val)
                elif "xoắn" in lbl:
                    nm = self._parse_nm(val)

            url_variants.setdefault(url, []).append((name, price, hp, nm))

        # ── Scrambler models ──────────────────────────────────────
        for li in soup.select("li.link.-cursor"):
            sheet = li.select_one("div.model-sheet")
            if not sheet:
                continue

            a = li.select_one("a[href*='/scrambler/']")
            if not a:
                continue

            href = a.get("href", "")
            url = self._fix_url(href)

            title_el = sheet.select_one("div.title")
            raw = clean_text(title_el.get_text()) if title_el else clean_text(a.get_text())
            name = raw if "scrambler" in raw.lower() else f"Scrambler {raw}"

            if (url, name.lower()) in seen:
                continue
            seen.add((url, name.lower()))

            url_variants.setdefault(url, []).append((name, None, None, None))

        # Scrambler models đã được cover bởi /scrambler/ URLs.
        # Skip /models/icon|nightshift|full-throttle để tránh duplicate.
        scrambler_slugs = {"icon", "nightshift", "full-throttle"}

        # ── Swiper slides backup ─────────────────────────────────
        for a in soup.select("a.swiper-slide-wrapper[href]"):
            href = a.get("href", "")
            if not href or "scramblerducati" in href:
                continue

            url = self._fix_url(href)
            slug = url.rstrip("/").split("/")[-1]
            if slug in self.SKIP_SLUGS:
                continue
            if slug in scrambler_slugs and "/models/" in url:
                continue

            t_el = a.select_one("p.title")
            if not t_el:
                continue

            name = clean_text(t_el.get_text())
            if not name or (url, name.lower()) in seen:
                continue
            seen.add((url, name.lower()))

            url_variants.setdefault(url, []).append((name, None, None, None))

        return url_variants

    # ─── DETAIL PAGE ─────────────────────────────────────────────

    def _scrape_detail(self, url: str) -> dict | None:
        try:
            resp = self.get(url)
            soup = make_soup(resp.text)
        except Exception as e:
            logger.debug(f"[ducati] Fetch failed {url}: {e}")
            return None

        default_specs = {}
        variant_specs = []

        # sheets-data: thường là thông số chung hoặc fallback tốt cho trang đơn.
        for sheet in soup.select("section.sheets-data"):
            dl = sheet.select_one("dl.list")
            if not dl:
                continue

            for dt, dd in zip(dl.select("dt.term"), dl.select("dd.definition")):
                self._apply(
                    dt.get_text(strip=True).lower(),
                    dd.get_text(" ", strip=True),
                    default_specs,
                )

        # ds-tables: parse tất cả table và tất cả div.def để bắt đúng từng variant.
        for table in soup.select("section.ds-tables div.table"):
            for row in table.select("dl.row"):
                dt_el = row.select_one("dt.term")
                if not dt_el:
                    continue

                label = dt_el.get_text(strip=True).lower()
                def_els = row.select("dd.definition div.def")

                # Một số trang có dd.definition nhưng không chia div.def rõ ràng.
                if not def_els:
                    dd_el = row.select_one("dd.definition")
                    if not dd_el:
                        continue
                    value = dd_el.get_text(" ", strip=True)
                    self._apply(label, value, default_specs)
                    continue

                for idx, def_el in enumerate(def_els):
                    while len(variant_specs) <= idx:
                        variant_specs.append({})

                    limiter = def_el.select_one("div.limiter")
                    value = (
                        limiter.get_text(" ", strip=True)
                        if limiter
                        else def_el.get_text(" ", strip=True)
                    )
                    self._apply(label, value, variant_specs[idx])

        # Merge default vào variant sau cùng, để variant-specific values không bị default ghi đè.
        for variant in variant_specs:
            self._merge_missing(variant, default_specs)

        # Scrambler pages: cấu trúc khác hoàn toàn.
        for row in soup.select("div.c-ch-bike-specs__row"):
            lbl_el = row.select_one("p.c-ch-bike-specs__label")
            val_el = row.select_one("p.c-ch-bike-specs__value")
            if lbl_el and val_el:
                self._apply_scrambler(
                    lbl_el.get_text(strip=True).lower(),
                    val_el.get_text(" ", strip=True),
                    default_specs,
                )

        slug = url.rstrip("/").split("/")[-1]
        logger.info(
            f"    [{slug:<30}] "
            f"cc={default_specs.get('displacement_cc') or '—'} "
            f"hp={default_specs.get('horsepower_hp') or '—'} "
            f"wt={default_specs.get('weight_kg') or '—'} "
            f"variants={len(variant_specs)}"
        )

        return {
            "default": default_specs,
            "variants": variant_specs,
        }

    def _apply(self, label: str, value: str, specs: dict):
        vl = value.lower()

        # ── Displacement ─────────────────────────────────────────
        if (
            "displacement" in label
            or "phân khối" in label
            or ("dung tích" in label and "bình" not in label and "thùng" not in label)
        ):
            if "cc" in vl and "displacement_cc" not in specs:
                m = re.search(r"(\d[\d.,]*)\s*cc", vl)
                if m:
                    cc = self._num(m.group(1))
                    if cc and 50 < cc < 3000:
                        specs["displacement_cc"] = cc

        # ── Horsepower ───────────────────────────────────────────
        elif any(x in label for x in ["power", "công suất", "sức mạnh"]):
            if "horsepower_hp" not in specs:
                hp = self._parse_hp(value)
                if hp:
                    specs["horsepower_hp"] = hp

        # ── Torque ───────────────────────────────────────────────
        elif any(x in label for x in ["torque", "mô-men", "mô men", "mômen", "momen", "xoắn"]):
            if "torque_nm" not in specs:
                nm = self._parse_nm(value)
                if nm:
                    specs["torque_nm"] = nm

        # ── Weight: ưu tiên kerb/wet > wet-no-fuel > dry ─────────
        elif any(x in label for x in [
            "wet weight", "kerb weight", "dry weight", "weight",
            "trọng lượng", "khối lượng",
        ]):
            m = re.search(r"(\d[\d.,]*)\s*kg", vl)
            if m:
                w = self._num(m.group(1))
                if w and 50 < w < 400:
                    new_type = self._detect_weight_type(label)
                    old_type = specs.get("weight_type")

                    if "weight_kg" not in specs or self._weight_type_priority(new_type) >= self._weight_type_priority(old_type):
                        specs["weight_kg"] = w
                        specs["weight_type"] = new_type

        # ── Seat height ──────────────────────────────────────────
        elif any(x in label for x in ["seat height", "chiều cao yên", "độ cao yên", "ghế"]):
            if "seat_height_mm" not in specs:
                m = re.search(r"(\d{3,4})\s*mm", value.lower())
                if m:
                    s = float(m.group(1))
                    if 500 < s < 1200:
                        specs["seat_height_mm"] = s

        # ── Tank ─────────────────────────────────────────────────
        elif any(x in label for x in [
            "fuel tank", "tank capacity", "bình xăng", "bình nhiên liệu",
            "thùng nhiên liệu", "dung tích bình", "dung tích thùng",
        ]):
            if "tank_liter" not in specs:
                m = re.search(r"(\d[\d.,]*)\s*(?:l|lít|liters?|litres?)\b", vl)
                if m:
                    tank = self._num(m.group(1))
                    if tank and 2 <= tank <= 35:
                        specs["tank_liter"] = tank

        # ── Cylinders ────────────────────────────────────────────
        elif label.strip() in ("type", "engine", "động cơ", "cấu tạo", "loại") and "cylinders" not in specs:
            cylinders = self._parse_cylinders(vl)
            if cylinders:
                specs["cylinders"] = cylinders

    # ─── SCRAMBLER DETAIL ────────────────────────────────────────

    def _apply_scrambler(self, label: str, value: str, specs: dict):
        val = value.split("\n")[0].strip()
        vl = val.lower()

        # VALUE-FIRST: nếu value chứa cc thì luôn parse displacement, kể cả label bị sai.
        if "cc" in vl and "displacement_cc" not in specs:
            m = re.search(r"(\d[\d.,]*)\s*cc", vl)
            if m:
                cc = self._num(m.group(1))
                if cc and 50 < cc < 3000:
                    specs["displacement_cc"] = cc
            return

        if any(x in label for x in ["sức mạnh", "công suất", "power"]):
            if "horsepower_hp" not in specs:
                hp = self._parse_hp(val)
                if hp:
                    specs["horsepower_hp"] = hp

        elif any(x in label for x in ["mô-men", "mô men", "xoắn", "torque"]):
            if "torque_nm" not in specs:
                nm = self._parse_nm(val)
                if nm:
                    specs["torque_nm"] = nm

        elif any(x in label for x in ["trọng lượng", "khối lượng", "weight"]):
            m = re.search(r"(\d[\d.,]*)\s*kg", vl)
            if m:
                w = self._num(m.group(1))
                if w and 50 < w < 400:
                    new_type = self._detect_weight_type(label)
                    old_type = specs.get("weight_type")
                    if "weight_kg" not in specs or self._weight_type_priority(new_type) >= self._weight_type_priority(old_type):
                        specs["weight_kg"] = w
                        specs["weight_type"] = new_type

        elif "chiều cao" in label and any(x in label for x in ["ghế", "yên"]):
            if "seat_height_mm" not in specs:
                m = re.search(r"(\d{3,4})\s*mm", val.lower())
                if m:
                    s = float(m.group(1))
                    if 500 < s < 1200:
                        specs["seat_height_mm"] = s

        elif any(x in label for x in [
            "bình xăng", "dung tích bình", "dung tích thùng nhiên liệu", "fuel tank",
        ]):
            if "tank_liter" not in specs:
                m = re.search(r"(\d[\d.,]*)\s*(?:l|lít|liters?|litres?)\b", vl)
                if m:
                    tank = self._num(m.group(1))
                    if tank and 2 <= tank <= 35:
                        specs["tank_liter"] = tank

        elif label.strip() in ("loại", "type", "engine") and "cylinders" not in specs:
            cylinders = self._parse_cylinders(vl)
            if cylinders:
                specs["cylinders"] = cylinders

    # ─── HELPERS ─────────────────────────────────────────────────

    def _normalize_model_name(self, name: str) -> str:
        return re.sub(r"\s+", " ", clean_text(name or "").lower()).strip()

    def _map_fallback_variants_by_name(self, slug: str, fallback_variants: list[dict]) -> dict:
        order = self.VARIANT_ORDER_OVERRIDES.get(slug)
        if not order:
            return {}

        mapped = {}
        for idx, model_key in enumerate(order):
            if idx < len(fallback_variants):
                mapped[model_key] = fallback_variants[idx]
        return mapped

    def _apply_static_patch(self, record: dict):
        model_key = self._normalize_model_name(record.get("model_name"))
        patch = self.STATIC_SPEC_PATCHES.get(model_key)
        if not patch:
            return

        for key, value in patch.items():
            # Với Hypermotard, các field này từ trang chính có thể là nav-card/dry-weight
            # hoặc missing. Patch bằng exact model để tránh null và tránh SP bị lẫn bản thường.
            record[key] = value

    def _select_variant_detail(self, idx: int, default_detail: dict, variant_details: list[dict]) -> dict:
        if idx < len(variant_details):
            detail = variant_details[idx].copy()
            self._merge_missing(detail, default_detail)
            return detail
        return default_detail.copy()

    def _bundle_has_missing_core(self, detail_bundle: dict) -> bool:
        default_detail = detail_bundle.get("default", {})
        variant_details = detail_bundle.get("variants", [])

        if any(default_detail.get(f) is None for f in self.FALLBACK_CHECK_FIELDS):
            return True

        return any(
            any(variant.get(f) is None for f in self.FALLBACK_CHECK_FIELDS)
            for variant in variant_details
        )

    def _merge_missing(self, target: dict, fallback: dict):
        for key, value in fallback.items():
            if target.get(key) is None and value is not None:
                target[key] = value

    def _detect_weight_type(self, label: str) -> str:
        label = label.lower()
        if "kerb" in label or "curb" in label:
            return "kerb"
        if "ướt" in label or "wet" in label:
            if "no fuel" in label or "without fuel" in label or "không nhiên liệu" in label or "không có nhiên liệu" in label:
                return "wet_no_fuel"
            return "wet"
        if "khô" in label or "thô" in label or "dry" in label:
            return "dry"
        return "unknown"

    def _weight_type_priority(self, weight_type: str | None) -> int:
        priority = {
            None: 0,
            "unknown": 1,
            "dry": 2,
            "wet_no_fuel": 3,
            "wet": 4,
            "kerb": 5,
        }
        return priority.get(weight_type, 1)

    def _parse_cylinders(self, text: str):
        v = text.lower()
        if re.search(r"\bv[\s-]?4\b|4[\s-]?(cyl|cylinder|xi)", v):
            return 4
        if re.search(
            r"\bl[\s-]?twin\b|\bv[\s-]?2\b|v-twin|twin-cylinder|"
            r"2[\s-]?(cyl|cylinder|xi)|parallel twin|inline twin|testastretta",
            v,
        ):
            return 2
        if re.search(r"single[\s-]?(cyl|cylinder)?|\bmono\b|1[\s-]?(cyl|cylinder|xi)", v):
            return 1
        return None

    def _num(self, text: str):
        """Parse number strings like 1,158 / 1.158 / 937,3 / 937.3 safely."""
        if text is None:
            return None

        s = str(text).strip().replace(" ", "")
        if not s:
            return None

        # Contains both thousand and decimal separators.
        if "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):
                # Example: 1.158,5 -> 1158.5
                s = s.replace(".", "").replace(",", ".")
            else:
                # Example: 1,158.5 -> 1158.5
                s = s.replace(",", "")
        elif "," in s:
            parts = s.split(",")
            if len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3:
                # Example: 1,158 -> 1158
                s = parts[0] + parts[1]
            else:
                # Example: 937,3 -> 937.3
                s = s.replace(",", ".")
        elif "." in s:
            parts = s.split(".")
            if len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3:
                # Example: 1.158 -> 1158
                s = parts[0] + parts[1]

        try:
            return float(s)
        except Exception:
            return None

    def _f(self, text: str):
        return self._num(text)

    def _fix_url(self, href: str) -> str:
        url = href if href.startswith("http") else BASE + href
        url = re.sub(r"/models//", "/models/", url)
        return url.replace("https://www.ducativietnam.com", BASE).rstrip("/")

    def _parse_price(self, text: str):
        if not text:
            return None

        raw = re.sub(r"[^\d]", "", re.sub(r"(?i)Từ\s*", "", text))
        return int(raw) if raw else None

    def _parse_hp(self, value: str):
        vl = value.lower()

        m = re.search(r"(\d[\d.,]*)\s*(?:hp|mã lực|horsepower)\b", vl)
        if m:
            return self._num(m.group(1))

        m = re.search(r"(\d[\d.,]*)\s*kw\b", vl)
        if m:
            kw = self._num(m.group(1))
            return round(kw * 1.341, 1) if kw else None

        return None

    def _parse_nm(self, value: str):
        vl = value.lower()

        m = re.search(r"(\d[\d.,]*)\s*nm\b", vl)
        if m:
            return self._num(m.group(1))

        m = re.search(r"(\d[\d.,]*)\s*lb\.?\s*ft\b", vl)
        if m:
            lbft = self._num(m.group(1))
            return round(lbft * 1.356, 1) if lbft else None

        return None

    def _validate_record(self, record: dict):
        warnings = []

        checks = [
            ("displacement_cc", 50, 3000, "bad displacement"),
            ("horsepower_hp", 5, 260, "bad horsepower"),
            ("torque_nm", 5, 260, "bad torque"),
            ("weight_kg", 50, 450, "bad weight"),
            ("seat_height_mm", 500, 1200, "bad seat height"),
            ("tank_liter", 2, 35, "bad tank"),
        ]

        for field, low, high, message in checks:
            value = record.get(field)
            if value is not None and not (low <= value <= high):
                warnings.append(f"{message}: {field}={value}")

        if record.get("price_vnd") not in (None, "contact"):
            price = record.get("price_vnd")
            if not isinstance(price, (int, float)) or price <= 0:
                warnings.append(f"bad price: price_vnd={price}")

        if warnings:
            logger.warning(
                f"[ducati][validate] {record.get('model_name')}: {', '.join(warnings)}"
            )

        return record

    def _detect_category(self, name: str) -> str:
        n = name.lower()
        for cat, kws in self.CATEGORY_MAP:
            if any(k in n for k in kws):
                return cat
        return "other"