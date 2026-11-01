import time
from scrapers.base_scraper import BaseScraper
from utils.parser import make_soup, clean_text
from utils.logger import get_logger
from config.settings import BRAND_URLS
import re

logger = get_logger(__name__)

# Since October 2026 ducativietnam.com redirects to Ducati Asia Pacific's Vietnam site, a
# WordPress site with one "model" post per page. Its pages carry the Vietnamese retail price
# ("Retail Price (VND)") and a short spec block (displacement / power / torque, sometimes
# weight); weight, seat height and tank come from the ducati.com global tech-spec page the VN
# page links to, labelled oem_foreign.
VN_BASE = "https://ducatiasiapacific.com/vietnam"
MODEL_LIST_API = VN_BASE + "/wp-json/wp/v2/model?per_page=100&_fields=slug,link"
WW = "https://www.ducati.com/ww/en/bikes/"


class DucatiScraper(BaseScraper):
    brand = "ducati"
    base_url = BRAND_URLS["ducati"]

    # VN page slug -> (model name, ducati.com tech-spec page). The tech-spec page is None when
    # the VN page links one itself; it is given here when the VN page links none or a page of
    # another model. Road bikes in series production only (user decision 2026-10-30).
    PAGES = {
        "panigale-v2":               ("Panigale V2", None),
        "panigale-v2s":              ("Panigale V2 S", None),
        "panigale-v4":               ("Panigale V4", None),
        "panigale-v4-s":             ("Panigale V4 S", None),
        "panigale-v4-r":             ("Panigale V4 R", None),
        "streetfighter-v2":          ("Streetfighter V2", None),
        "streetfighter-v2-s":        ("Streetfighter V2 S", None),
        "streetfighter-v4":          ("Streetfighter V4", WW + "streetfighter/streetfighter-v4?tab=Tech%20Spec"),
        "streetfighter-v4s":         ("Streetfighter V4 S", WW + "streetfighter/streetfighter-v4?tab=Tech%20Spec"),
        "monster-v2":                ("Monster", WW + "monster/monster?tab=Tech%20Spec"),
        "monster-plus-v2":           ("Monster+", WW + "monster/monster?tab=Tech%20Spec"),
        "multistrada-v2":            ("Multistrada V2", None),
        "multistrada-v2-s":          ("Multistrada V2 S", None),
        "multistrada-v4":            ("Multistrada V4", None),
        "multistrada-v4-s":          ("Multistrada V4 S", None),
        "multistrada-v4-rs":         ("Multistrada V4 RS", None),
        "multistrada-v4-rally":      ("Multistrada V4 Rally", None),
        "multistrada-v4-pikes-peak": ("Multistrada V4 Pikes Peak",
                                      WW + "multistrada/multistrada-v4-pikes-peak/insights?tab=Tech%20Spec"),
        "diavel-v4":                 ("Diavel V4", None),
        "diavel-v4-rs":              ("Diavel V4 RS", None),
        "xdiavel-v4":                ("XDiavel V4", None),
        "hypermotard-698-mono":      ("Hypermotard 698 Mono", None),
        "hypermotard-698-mono-nera": ("Hypermotard 698 Mono Nera", None),
        "hypermotard-v2":            ("Hypermotard V2", None),
        "hypermotard-v2-sp":         ("Hypermotard V2 SP", None),
        "desertx":                   ("DesertX", None),
        "desertx-discovery":         ("DesertX Discovery", None),
        "desertx-rally":             ("DesertX Rally", None),
        # the new 890 cc DesertX; its VN page links no tech-spec page
        "desertx-v2":                ("New DesertX", WW + "desertx/desertx-v2/insights?tab=Tech%20Spec"),
    }

    # Pages that are not a road model in series production: family / landing pages, limited and
    # replica editions, off-road competition bikes, campaign pages. A slug in neither list is
    # logged so new pages are noticed.
    SKIP_PAGES = {
        "panigale", "desertx-family", "hypermotard", "scrambler", "ducati-unica",
        "ducati-speciale", "limited-series", "racing-replica", "racing-real", "formula-73",
        "panigale-v4-tricolore", "panigale-v4-marquez-2025-world-champion-replica",
        "panigale-v2-mm93", "panigale-v2-fb63", "multistrada-v4-voyagers",
        "desmo250-mx", "desmo450-mx", "desmo450-mx-factory", "desmo450-enduro",
    }

    # Scrambler models: the VN site's Scrambler page links to scramblerducati.com, which holds
    # the specs (no VN price -> on request). Only the models in the current range.
    SCRAMBLER_PAGE = VN_BASE + "/model/scrambler/"
    SCRAMBLER = {
        "Scrambler Icon":          "https://scramblerducati.com/ww/bike/icon/",
        "Scrambler Icon Dark":     "https://www.scramblerducati.com/en/bikes/icon-dark/",
        "Scrambler Full Throttle": "https://scramblerducati.com/ww/bike/full-throttle/",
        "Scrambler Nightshift":    "https://scramblerducati.com/ww/bike/nightshift/",
    }

    # Model years from the user's register of current models (data/specs/All Brand Model.docx,
    # user decision 2026-10-30: its years are the reference). Pages report no model year. The
    # year goes into the model name, as the BMW scraper does for "S 1000 R 2025": the rows
    # crawled from ducativietnam.com until 2026-10-13 have no year, so a model now on sale gets
    # its own key and history, and the old row stays as a discontinued model.
    # DesertX Rally (register: 2024) keeps its plain name: no page holds its specs any more, and
    # build_canonical backfills them from the earlier crawls of the same name.
    MODEL_YEARS = {
        "Panigale V2 S": 2025, "Panigale V4": 2025, "Panigale V4 S": 2025,
        "Streetfighter V2": 2025, "Streetfighter V2 S": 2025, "Streetfighter V4 S": 2025,
        "Multistrada V2 S": 2025, "Multistrada V4 S": 2025, "Multistrada V4 RS": 2026,
        "Diavel V4": 2025, "Hypermotard 698 Mono": 2024, "DesertX": 2025,
        "Scrambler Icon": 2026, "Scrambler Icon Dark": 2025,
        "Scrambler Full Throttle": 2025, "Scrambler Nightshift": 2025,
    }

    CATEGORY_MAP = [
        ("sport", ["panigale", "supersport"]),
        ("naked", ["monster", "hypermotard", "streetfighter"]),
        ("adventure", ["multistrada", "desertx"]),
        ("cruiser", ["diavel"]),
        ("scrambler", ["scrambler", "icon", "nightshift", "throttle"]),
    ]

    PRICE_RE = re.compile(r"Retail Price\s*\(VND\)\s*:?\s*([\d][\d.,]*)", re.I)

    def scrape(self) -> list[dict]:
        data = []
        try:
            pages = {p["slug"]: p["link"] for p in self.get(MODEL_LIST_API).json()}
        except Exception as e:
            logger.error(f"[ducati] Cannot read the model list: {e}")
            return data
        logger.info(f"[ducati] {len(pages)} model pages on the VN site")

        for slug in sorted(set(pages) - set(self.PAGES) - self.SKIP_PAGES):
            logger.warning(f"[ducati] unclassified model page (add to PAGES or SKIP_PAGES): {slug}")
        for slug in sorted(set(self.PAGES) - set(pages)):
            logger.warning(f"[ducati] page gone from the VN site: {slug}")

        for slug, (name, ww_url) in self.PAGES.items():
            if slug in pages:
                record = self._scrape_vn_page(pages[slug], name, ww_url)
                if record:
                    data.append(record)

        if "scrambler" in pages:
            for name, url in self.SCRAMBLER.items():
                record = self._scrape_scrambler(name, url)
                if record:
                    data.append(record)

        logger.info(f"[ducati] Total: {len(data)} models")
        return data

    def _fetch_soup(self, url: str):
        # one extra attempt after a pause: both Ducati sites sometimes drop the connection
        for attempt in (1, 2):
            try:
                return make_soup(self.get(url).text)
            except Exception as e:
                logger.warning(f"[ducati] Fetch failed (attempt {attempt}) {url}: {e}")
                time.sleep(10)
        return None

    def _new_record(self, name: str, url: str) -> dict:
        record = self.empty_record(url)
        year = self.MODEL_YEARS.get(name)
        record["model_name"] = f"{name} {year}" if year else name
        record["availability"] = "available"
        record["category"] = self._detect_category(name)
        return record

    def _scrape_vn_page(self, url: str, name: str, ww_url: str | None) -> dict | None:
        soup = self._fetch_soup(url)
        if soup is None:
            return None
        record = self._new_record(name, url)

        text = " ".join(soup.get_text(" ").split())
        m = self.PRICE_RE.search(text)   # the page's own price comes first (hero block)
        record["price_vnd"] = self._parse_price(m.group(1)) if m else "contact"

        # VN spec block: one tab per variant. Only the tab labelled with this model is used (the
        # Multistrada V4 S page shows the Multistrada V4 tab); otherwise every field comes from
        # the tech-spec page, matched there by its own label.
        want = self._squash(name)
        vn = next((s for label, s in self._vn_spec_tabs(soup) if self._squash(label) == want), None)
        if vn is None:
            logger.info(f"    [ducati] {name}: no VN spec tab for this model")
        for key, value in (vn or {}).items():
            record[key] = value

        # missing fields from the ducati.com tech-spec page, labelled oem_foreign
        if ww_url is None:
            links = [a["href"] for a in soup.select("a[href]")
                     if a["href"].startswith(WW) and re.search(r"tech|openTechSpec", a["href"], re.I)]
            ww_url = links[0] if links else None
        if ww_url:
            bundle = self._scrape_detail(ww_url)
            if bundle:
                detail = self._detail_for_variant(name, bundle)
                if record.get("weight_kg") not in (None, "", 0):
                    detail.pop("weight_type", None)   # weight_type travels with weight_kg
                self.fill_missing(record, detail, "oem_foreign", ww_url)
        else:
            logger.warning(f"[ducati] {name}: no tech-spec page")

        return self._finish(record)

    def _scrape_scrambler(self, name: str, url: str) -> dict | None:
        bundle = self._scrape_detail(url)
        if not bundle:
            return None
        record = self._new_record(name, self.SCRAMBLER_PAGE)
        record["price_vnd"] = "contact"
        self.fill_missing(record, self._detail_for_variant(name, bundle), "oem_foreign", url)
        return self._finish(record)

    def _finish(self, record: dict) -> dict | None:
        if not any(record.get(f) for f in ("displacement_cc", "horsepower_hp", "torque_nm", "weight_kg")):
            # Still listed on the VN site, but no page holds its specs (the DesertX Rally's
            # ducati.com page is gone): keep the row; build_canonical backfills the specs from
            # the last crawl of the same model and records it in backfilled_fields.
            logger.warning(f"[ducati] {record['model_name']}: listed, but no specs on any page")
        record = self._validate_record(record)
        p = record["price_vnd"]
        p_str = f"{p / 1e6:>6.0f}M" if isinstance(p, (int, float)) else "contact"
        logger.info(f"  → {record['model_name']:28s} | {p_str} | {record['displacement_cc'] or '—'}cc"
                    f" | {record['horsepower_hp'] or '—'}hp | {record['weight_kg'] or '—'}kg")
        return record

    @staticmethod
    def _squash(name: str) -> str:
        """'New Streetfighter V4S' and 'Streetfighter V4 S' -> 'streetfighterv4s'."""
        return re.sub(r"[^a-z0-9+]", "", re.sub(r"^\s*new\s*", "", (name or "").lower()))

    def _vn_spec_tabs(self, soup) -> list[tuple[str, dict]]:
        """(tab label, specs) for each tab of the VN page's Tech Spec block."""
        out = []
        for wrap in soup.select("div.d-tabs-wrap"):
            labels = [clean_text(a.get_text(" ", strip=True)) for a in wrap.select("a.d-tab.specification_comparison")]
            contents = wrap.find_all("div", attrs={"data-js-tabswitch-content": True}, recursive=False)
            if not labels or len(labels) != len(contents):
                continue
            for label, content in zip(labels, contents):
                specs = {}
                dl = content.select_one("section.sheets-data dl.list")
                if dl:
                    for dt, dd in zip(dl.select("dt.term"), dl.select("dd.definition")):
                        self._apply(dt.get_text(strip=True).lower(), dd.get_text(" ", strip=True), specs)
                out.append((re.sub(r"^New\s*", "", label), specs))
            if out:
                break
        return out

    # ─── DETAIL PAGE ─────────────────────────────────────────────

    def _scrape_detail(self, url: str) -> dict | None:
        # ducati.com sometimes drops the connection; one extra attempt after a pause.
        soup = None
        for attempt in (1, 2):
            try:
                soup = make_soup(self.get(url).text)
                break
            except Exception as e:
                logger.warning(f"[ducati] Fetch failed (attempt {attempt}) {url}: {e}")
                time.sleep(10)
        if soup is None:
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
        # Column count = number of variant tabs. Some pages have a broken row whose
        # div.def list swallows the following rows (35 "columns" on streetfighter-v4);
        # rows that don't have exactly one value per tab are skipped.
        n_tabs = len(self._tab_labels(soup))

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

                if n_tabs and len(def_els) != n_tabs:
                    logger.info(f"    [ducati] skip malformed row '{label}': {len(def_els)} values for {n_tabs} tabs")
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
            "variant_names": self._variant_tab_names(soup, len(variant_specs)),
        }

    def _variant_tab_names(self, soup, n_columns: int) -> list[str]:
        """Column labels of the ds-tables spec table: the <ul class="tabs"> whose
        data-js-tabswitch-trigger items switch the table's columns. [] if they don't line up."""
        names = self._tab_labels(soup)
        return names if n_columns and len(names) == n_columns else []

    def _tab_labels(self, soup) -> list[str]:
        section = soup.select_one("section.ds-tables")
        tabs = section.find_previous("ul", class_="tabs") if section else None
        if not tabs:
            return []
        return [clean_text(a.get_text(" ", strip=True)) for a in tabs.select("li.tab a.d-tab")]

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

        elif "seat height" in label or ("chiều cao" in label and any(x in label for x in ["ghế", "yên"])):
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

    def _detail_for_variant(self, nav_name: str, bundle: dict) -> dict:
        """Specs for one nav variant from a page bundle, matched by tab label."""
        default = bundle.get("default", {})
        columns = bundle.get("variants", [])
        names = bundle.get("variant_names", [])

        if len(columns) == 1:
            detail = columns[0].copy()
        elif columns:
            matched = self._match_variant_column(nav_name, names, columns)
            # No label match: keep only values every column agrees on, never borrow a sibling's.
            detail = matched.copy() if matched is not None else self._common_values(columns)
        else:
            detail = {}

        self._merge_missing(detail, default)
        return detail

    def _match_variant_column(self, nav_name: str, names: list[str], columns: list[dict]):
        nav = self._normalize_model_name(nav_name)
        labels = [self._normalize_model_name(n) for n in names]
        for label, column in zip(labels, columns):
            if label == nav:
                return column
        # Tabs often drop the family name: tab "V4 s" for nav "Multistrada V4 S".
        best = None
        for label, column in zip(labels, columns):
            if label and nav.endswith(" " + label) and (best is None or len(label) > len(best[0])):
                best = (label, column)
        return best[1] if best else None

    def _common_values(self, columns: list[dict]) -> dict:
        common = {}
        for key in set().union(*columns):
            values = {c.get(key) for c in columns}
            if len(values) == 1 and None not in values:
                common[key] = values.pop()
        if "weight_kg" not in common:
            common.pop("weight_type", None)  # weight_type travels with weight_kg
        return common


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
