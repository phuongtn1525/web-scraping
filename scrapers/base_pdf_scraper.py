import re
import glob
import unicodedata
from pathlib import Path
from datetime import datetime
 
import pdfplumber
 
try:
    import pytesseract
    from pytesseract import Output
    OCR_OK = True
except ImportError:
    OCR_OK = False
 
 
# ---------- tiện ích dùng chung ----------
def fold(s: str) -> str:
    """Khử dấu tiếng Việt -> ascii thường, để match label bất chấp dấu/lỗi OCR."""
    s = str(s).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9\s/().-]", " ", s.lower())
 
 
def parse_number(s):
    """Chuẩn số VN: '1.084'->1084 ; '15,0'->15.0 ; '348.36'->348.36"""
    s = str(s).strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):          # 1.084 = dấu nghìn
        return float(s.replace(".", ""))
    if "," in s:                                        # 15,0 = thập phân
        return float(s.replace(".", "").replace(",", "."))
    try:
        return float(s)
    except ValueError:
        return None
 
 
# đơn vị mong đợi cho từng field (lọc đúng số, tránh bắt nhầm số bên cạnh)
FIELD_UNIT = {
    "displacement_cc": r"cm3|cc\b",
    "weight_kg":       r"kg\b",
    "tank_liter":      r"lít|lit\b|litres|liters|L\b",
    "seat_height_mm":  r"mm\b",
    "horsepower_hp":   r"hp\b|ps\b|kw\b",
    "torque_nm":       r"nm\b",
    "cylinders":       r"xi-lanh|xy-lanh|xi lanh|cylinder",
}
 
SANITY = {
    "displacement_cc": (50, 2600), "weight_kg": (100, 460),
    "tank_liter": (5, 35), "seat_height_mm": (600, 950),
    "horsepower_hp": (5, 350), "torque_nm": (5, 250), "cylinders": (1, 6),
}
 
CANONICAL_FIELDS = [
    "brand", "model_name", "model_year", "category",
    "price_vnd", "price_status",
    "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "weight_type", "seat_height_mm", "tank_liter",
    "source", "spec_source", "spec_source_market", "spec_is_foreign",
    "source_url", "scraped_at", "pdf_notes",
]
 
 
class BasePdfScraper:
    """Kế thừa và khai báo các thuộc tính bên dưới cho từng hãng."""
 
    brand = "unknown"
    pdf_dir = "data/raw-pdf/unknown"
    label_aliases: dict = {}        # {'chieu cao yen': 'seat_height_mm', ...}
    model_map: dict = {}            # {'CB350Hness': {'model_name':..., 'category':...}}
    default_category = "other"
    weight_type = "unknown"
    spec_source_market = "VN"
    spec_is_foreign = False
    ocr_lang = "vie"
    col_split_ratio = 0.5           # tách nửa trang (layout 2 cột)
    section_anchor = None           # regex xác định trang chứa spec (None = mọi trang)
    variant_key = None              # mã biến thể ưu tiên (sổ tay nhiều biến thể)
 
    # ---------- 1. DISCOVER ----------
    def discover(self) -> list:
        """Quét TẤT CẢ pdf trong thư mục hãng (không hardcode 1 file)."""
        return sorted(glob.glob(str(Path(self.pdf_dir) / "*.pdf")))
 
    # ---------- 2. DETECT ----------
    @staticmethod
    def detect_type(pdf) -> str:
        chars = sum(len(p.extract_text() or "") for p in pdf.pages[:5])
        return "text" if chars > 100 else "image"
 
    # ---------- 3. LOCATE ----------
    def locate_pages(self, pdf) -> list:
        """Tìm trang chứa spec. Sổ tay dày -> chỉ lấy vùng spec, không quét cả cuốn."""
        if not self.section_anchor:
            return list(range(len(pdf.pages)))
        anchor, section = [], []
        for i, page in enumerate(pdf.pages):
            f = fold(page.extract_text() or "")
            if re.search(self.section_anchor["section"], f):
                section.append(i)
            if re.search(self.section_anchor["key"], f):
                anchor.append(i)
        if not anchor:
            return section or list(range(len(pdf.pages)))
        lo, hi = min(anchor) - 2, max(anchor) + 2
        return [i for i in (section or anchor) if lo <= i <= hi]
 
    # ---------- 4. EXTRACT ----------
    def extract_lines(self, pdf, pages, kind) -> list:
        return (self._lines_ocr(pdf) if kind == "image"
                else self._lines_text(pdf, pages))
 
    def _lines_text(self, pdf, pages, tol=4) -> list:
        """Gom chữ thành dòng theo toạ độ; tách nửa trái/phải cho layout 2 cột."""
        lines = []
        for i in pages:
            page = pdf.pages[i]
            mid = page.width * self.col_split_ratio
            for lo, hi in [(0, mid), (mid, page.width)]:
                words = [w for w in page.extract_words() if lo <= w["x0"] < hi]
                words.sort(key=lambda w: (w["top"], w["x0"]))
                cur, cur_top = [], None
                for w in words:
                    if cur_top is None or abs(w["top"] - cur_top) <= tol:
                        cur.append(w["text"]); cur_top = cur_top or w["top"]
                    else:
                        lines.append(" ".join(cur)); cur, cur_top = [w["text"]], w["top"]
                if cur:
                    lines.append(" ".join(cur))
        return lines
 
    def _lines_ocr(self, pdf, tol=18) -> list:
        """PDF ảnh -> OCR, gom dòng theo toạ độ y."""
        if not OCR_OK:
            return []
        lines = []
        for page in pdf.pages:
            img = page.to_image(resolution=200).original
            d = pytesseract.image_to_data(img, lang=self.ocr_lang, output_type=Output.DICT)
            ws = [(d["left"][i], d["top"][i], d["text"][i]) for i in range(len(d["text"]))
                  if d["text"][i].strip() and int(d["conf"][i]) > 30]
            ws.sort(key=lambda w: w[1])
            cur, cur_top = [], None
            for x, top, t in ws:
                if cur_top is None or top - cur_top <= tol:
                    cur.append((x, t)); cur_top = cur_top or top
                else:
                    lines.append(" ".join(t for _, t in sorted(cur)))
                    cur, cur_top = [(x, t)], top
            if cur:
                lines.append(" ".join(t for _, t in sorted(cur)))
        return lines
 
    # ---------- 5. PARSE ----------
    def parse_fields(self, lines) -> tuple:
        """Map label -> field, lấy số theo đơn vị, sanity. Trả (dict, notes)."""
        aliases = {fold(k): v for k, v in self.label_aliases.items()}
        found, notes = {}, []
 
        for idx, line in enumerate(lines):
            f = fold(line)
            cand = [(k, v) for k, v in aliases.items() if k in f]
            if not cand:
                continue
            field = max(cand, key=lambda kv: len(kv[0]))[1]     # alias dài nhất thắng
            unit = FIELD_UNIT.get(field, r"")
            # match label trên bản folded, nhưng LẤY SỐ TỪ DÒNG GỐC
            # (fold() xoá dấu phẩy -> '348,36' sẽ hỏng nếu lấy số từ folded)
            for probe in (line, lines[idx + 1] if idx + 1 < len(lines) else ""):
                m = re.search(rf"([\d][\d.,]*)\s*(?:{unit})", probe, re.IGNORECASE) if unit else None
                if m:
                    found.setdefault(field, []).append((probe, m.group(1)))
                    break
 
        rec, seen = {}, set()
        for field, hits in found.items():
            vals = []
            for raw, num in hits:
                if self.variant_key and self.variant_key.split("/")[0].lower() in fold(raw):
                    vals = [num]; break                      # ưu tiên đúng biến thể
                vals.append(num)
            uniq = sorted({parse_number(v) for v in vals if parse_number(v) is not None})
            if not uniq:
                continue
            if len(uniq) > 1 and not self.variant_key:
                notes.append(f"{field}: mơ hồ {uniq} -> null")
                continue
            val = uniq[0]
            lo, hi = SANITY.get(field, (None, None))
            if lo is not None and not (lo <= val <= hi):
                notes.append(f"{field}={val} ngoài khoảng -> null")
                continue
            rec[field] = val
            seen.add(field)
 
        for field in self.label_aliases.values():
            if field not in seen:
                notes.append(f"{field}: không có trong PDF -> null")
        return rec, notes
 
    # ---------- 6. MODEL IDENTITY ----------
    category_keywords: dict = {}     # {'sport': ['cbr','fireblade'], ...} - suy từ tên file
 
    def identify(self, pdf_path) -> dict:
        """Xác định model từ TÊN FILE.
        - Có trong model_map -> dùng metadata khai báo (chuẩn nhất).
        - KHÔNG có          -> vẫn xử lý: suy model_year + category từ tên file,
                               và gắn cờ 'unmapped' để biết mà bổ sung model_map sau.
        """
        stem = Path(pdf_path).stem
        for key, meta in self.model_map.items():
            if fold(key) in fold(stem):
                return meta
 
        # --- fallback cho file chưa khai báo ---
        ym = re.search(r"\b(20[12]\d)\b", stem)
        year = int(ym.group(1)) if ym else None
        name = re.sub(r"[_-]+", " ", stem).strip()
 
        cat = self.default_category
        fs = fold(stem)
        for c, kws in self.category_keywords.items():
            if any(k in fs for k in kws):
                cat = c
                break
 
        return {"model_name": name, "category": cat,
                "model_year": year, "unmapped": True}
 
    # ---------- 7. SCRAPE ----------
    def scrape(self) -> list:
        out = []
        for path in self.discover():
            try:
                with pdfplumber.open(path) as pdf:
                    kind = self.detect_type(pdf)
                    pages = self.locate_pages(pdf)
                    lines = self.extract_lines(pdf, pages, kind)
                specs, notes = self.parse_fields(lines)
                meta = self.identify(path)
                if meta.get("unmapped"):
                    notes.insert(0, f"CHƯA khai báo trong model_map "
                                    f"(tên/category/biến thể suy từ tên file)")
 
                rec = {k: None for k in CANONICAL_FIELDS}
                rec.update({
                    "brand": self.brand,
                    "model_name": meta.get("model_name"),
                    "model_year": meta.get("model_year"),
                    "category": meta.get("category", self.default_category),
                    "price_vnd": None, "price_status": None,   # PDF không có giá
                    "weight_type": self.weight_type,
                    "source": "pdf",
                    "spec_source": f"pdf_{kind}",
                    "spec_source_market": meta.get("market", self.spec_source_market),
                    "spec_is_foreign": meta.get("foreign", self.spec_is_foreign),
                    "source_url": path,
                    "scraped_at": datetime.now().strftime("%Y-%m-%d"),
                    "pdf_notes": "; ".join(notes),
                })
                rec.update(specs)
                out.append(rec)
            except Exception as e:
                print(f"    [{self.brand}] LỖI {Path(path).name}: {e}")
        return out