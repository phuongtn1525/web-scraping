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
    # WINDOWS: nếu đã cài Tesseract nhưng PATH chưa nhận, bỏ comment dòng dưới
    # và sửa đúng đường dẫn cài đặt của máy:
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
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
 
# quy đổi khi PDF ghi đơn vị khác chuẩn (vd chỉ có kW -> đổi ra HP)
UNIT_FACTOR = {
    "horsepower_hp": {"kw": 1.341, "ps": 0.98632},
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
    ocr_dpi = 300                 # DPI mặc định khi render trang để OCR
    ocr_passes = []               # nhiều DPI -> OCR nhiều lượt rồi hợp nhất (bù lỗi lẫn nhau)
    ocr_consensus = []            # vd [200, 300]: OCR nhiều DPI, chỉ nhận giá trị KHỚP NHAU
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
        """Tìm trang chứa spec.
        Tối ưu: sổ tay dày -> vùng 'Thông số kỹ thuật' luôn ở CUỐI,
        nên quét ngược từ trang cuối và dừng sớm (tránh đọc cả 300 trang)."""
        if not self.section_anchor:
            return list(range(len(pdf.pages)))
 
        n = len(pdf.pages)
        anchor, section = [], []
        for i in range(n - 1, -1, -1):                  # quét NGƯỢC từ cuối
            f = fold(pdf.pages[i].extract_text() or "")
            hit_sec = re.search(self.section_anchor["section"], f)
            hit_key = re.search(self.section_anchor["key"], f)
            if hit_sec:
                section.append(i)
            if hit_key:
                anchor.append(i)
            # đã có neo và đi qua khỏi vùng section -> dừng
            if anchor and not hit_sec and not hit_key and i < min(anchor) - 4:
                break
        if not anchor:
            return sorted(section)[-8:] if section else []
        lo, hi = min(anchor) - 3, max(anchor) + 3
        pages = sorted(set(section) | set(anchor))
        return [i for i in pages if lo <= i <= hi]
 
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
            print("    [OCR] chưa cài pytesseract -> bỏ qua file ảnh")
            return []
        lines = []
        for page in pdf.pages:
            img = page.to_image(resolution=self.ocr_dpi).original
            try:
                d = pytesseract.image_to_data(img, lang=self.ocr_lang, output_type=Output.DICT)
            except pytesseract.TesseractNotFoundError:
                print("    [OCR] CHƯA CÀI phần mềm Tesseract (pytesseract chỉ là lớp bọc).\n"
                      "          Windows: winget install -e --id UB-Mannheim.TesseractOCR\n"
                      "          Nhớ tick language data 'Vietnamese' khi cài.")
                return []
            except pytesseract.TesseractError as e:
                print(f"    [OCR] thiếu gói ngôn ngữ '{self.ocr_lang}'? chi tiết: {e}")
                return []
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
    # token mã thị trường ưu tiên (sổ tay đa thị trường: 'Kiểu V' = Việt Nam)
    market_tokens: list = []
    label_exclude: list = []      # nhãn gây nhầm cần loại (vd "khối lượng trọng tải tối đa")
    search_window = 1             # số dòng quét quanh dòng label để tìm số
    word_values: dict = {}        # {"cylinders": {"don": 1}} - giá trị viết bằng CHỮ
 
    def _score(self, context: str) -> int:
        """Chấm điểm 1 ứng viên: khớp biến thể +3, khớp mã thị trường VN +2.
        Xử lý mã VIẾT GỘP trong sổ tay: 'CRF1100AL4/D4/DL4' chứa cả DL4,
        nên ngoài so khớp nguyên mã còn so khớp phần đuôi (DL4, A3, D...)."""
        fc = fold(context)
        score = 0
        if self.variant_key:
            v = fold(self.variant_key)
            hit = v in fc
            if not hit:
                m = re.match(r"([a-z]+\d+)([a-z0-9]*)", v)
                if m:
                    base, suf = m.group(1), m.group(2)
                    # 'crf1100' xuất hiện và đuôi 'dl4' nằm trong chuỗi gộp
                    if base in fc and suf and re.search(rf"[/\s]{re.escape(suf)}\b", fc):
                        hit = True
            if hit:
                score += 3
        for tok in self.market_tokens:
            if fold(tok) in fc:
                score += 2
        return score
 
    def parse_fields(self, lines) -> tuple:
        """Map label -> field, lấy số theo đơn vị, sanity. Trả (dict, notes).
        Sổ tay đa biến thể/đa thị trường -> chấm điểm chọn đúng dòng thay vì lấy bừa."""
        aliases = {fold(k): v for k, v in self.label_aliases.items()}
        excludes = [fold(x) for x in self.label_exclude]
        found, notes = {}, []
 
        for idx, line in enumerate(lines):
            f = fold(line)
            if any(x in f for x in excludes):       # nhãn gây nhầm -> bỏ qua dòng
                continue
            cand = [(k, v) for k, v in aliases.items() if k in f]
            if not cand:
                continue
            best_alias = max(cand, key=lambda kv: len(kv[0]))
            field = best_alias[1]                                # alias dài nhất thắng
            spec = len(best_alias[0])                            # độ cụ thể của label
            unit = FIELD_UNIT.get(field, r"")
            if not unit:
                continue
            # Label có thể đứng RIÊNG một dòng, số nằm ở dòng khác (layout đan cột)
            # -> quét cửa sổ hai chiều quanh dòng label, gần nhất trước.
            w = self.search_window
            order = [0] + [d for k in range(1, w + 1) for d in (k, -k)]
            for d in order:
                j = idx + d
                if not (0 <= j < len(lines)):
                    continue
                probe = lines[j]
                if any(x in fold(probe) for x in excludes):
                    continue
                # cho phép tối đa 2 ký tự rác OCR chen giữa số và đơn vị (vd "851]mm")
                m = re.search(rf"([\d][\d.,]*)\s*[^\w\s]{{0,2}}\s*({unit})", probe, re.IGNORECASE)
                if not m:
                    # không có chữ số -> thử giá trị viết bằng CHỮ (vd "Xi-lanh đơn" = 1)
                    wmap = self.word_values.get(field, {})
                    fp = fold(probe)
                    # khớp theo RANH GIỚI TỪ, tránh 'don' dính vào 'dong co'
                    hit = next((v for w, v in wmap.items()
                                if re.search(rf"\b{re.escape(w)}\b", fp)), None)
                    if hit is not None:
                        found.setdefault(field, []).append((probe, str(hit), spec))
                        break
                    continue
                # nhiễu OCR: ký tự lạ dính ngay trước số (vd '©59 cc') -> bỏ qua
                head = probe[max(0, m.start() - 2):m.start()]
                if re.search(r"[^\w\s.,()/-]", head):
                    continue
                val = parse_number(m.group(1))
                # quy đổi nếu PDF ghi đơn vị khác (vd '11 kW' -> 14.8 HP)
                if val is not None:
                    f = UNIT_FACTOR.get(field, {}).get(m.group(2).strip().lower())
                    if f:
                        val = round(val * f, 1)
                lo, hi = SANITY.get(field, (None, None))
                # ngoài khoảng hợp lệ -> KHÔNG nhận, tiếp tục tìm dòng khác
                if val is None or (lo is not None and not (lo <= val <= hi)):
                    continue
                found.setdefault(field, []).append((probe, m.group(1), spec))
                break
 
        rec, seen = {}, set()
        for field, hits in found.items():
            top_spec = max(sp for _, _, sp in hits)
            scored = [(self._score(ctx) + (2 if sp == top_spec else 0),
                       parse_number(num), ctx)
                      for ctx, num, sp in hits]
            scored = [(s, v, c) for s, v, c in scored if v is not None]
            if not scored:
                continue
 
            best = max(s for s, _, _ in scored)
            picks = sorted({v for s, v, _ in scored if s == best})
 
            if best > 0 and len(picks) == 1:
                val = picks[0]                                  # khớp biến thể/thị trường
            elif len({v for _, v, _ in scored}) == 1:
                val = scored[0][1]                              # chỉ 1 giá trị duy nhất
            else:
                notes.append(f"{field}: mơ hồ {sorted({v for _, v, _ in scored})} -> null")
                continue
 
            lo, hi = SANITY.get(field, (None, None))
            if lo is not None and not (lo <= val <= hi):
                notes.append(f"{field}={val} ngoài khoảng -> null")
                continue
            rec[field] = val
            seen.add(field)
 
        for field in set(self.label_aliases.values()):
            if field not in seen:
                notes.append(f"{field}: không lấy được -> null")
        return rec, notes
 
    def _parse_consensus(self, line_sets):
        """Parse nhiều lần (nhiều DPI) rồi chỉ giữ field mà MỌI lần đọc đều cho
        cùng giá trị. Lệch nhau -> null (OCR không đáng tin ở field đó)."""
        results = [self.parse_fields(ls) for ls in line_sets]
        if len(results) == 1:
            return results[0]
 
        merged, notes = {}, []
        for r, n in results:
            notes.extend(n)
        keys = set().union(*[set(r) for r, _ in results])
        for k in keys:
            vals = [r.get(k) for r, _ in results if r.get(k) is not None]
            if len(vals) < len(results):
                notes.append(f"{k}: OCR không nhất quán (thiếu ở 1 lần đọc) -> null")
                continue
            if max(vals) - min(vals) < 0.05 * max(abs(v) for v in vals) + 0.01:
                merged[k] = vals[0]
            else:
                notes.append(f"{k}: OCR bất đồng {sorted(set(vals))} -> null")
        return merged, sorted(set(notes))
 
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
 
    def _multi_pass(self, pdf_path):
        """OCR nhiều lượt ở các DPI khác nhau rồi HỢP NHẤT.
        Lý do: OCR trên font cách điệu hỏng ngẫu nhiên theo từng con số —
        lượt này hụt thì lượt kia thường bắt được.
        Luật hợp nhất = BỎ PHIẾU ĐA SỐ:
          - giá trị được >=2 lượt đồng ý -> lấy (tin cậy cao)
          - chỉ 1 lượt duy nhất đọc được -> lấy (không có gì để đối chiếu)
          - các lượt chia đều, không ai quá bán -> null + ghi chú
        """
        results, all_notes = [], []
        base_dpi = self.ocr_dpi
        for dpi in self.ocr_passes:
            self.ocr_dpi = dpi
            with pdfplumber.open(pdf_path) as pdf:
                lines = self._lines_ocr(pdf)
            r, n = self.parse_fields(lines)
            results.append(r)
            all_notes.extend(n)
        self.ocr_dpi = base_dpi
 
        from collections import Counter
        merged, notes = {}, []
        fields = {f for r in results for f in r}
        for f in fields:
            vals = [r[f] for r in results if f in r]
            cnt = Counter(vals).most_common()
            top_val, top_n = cnt[0]
            if top_n >= 2 or len(vals) == 1:
                merged[f] = top_val
                if len(cnt) > 1:
                    notes.append(f"{f}={top_val} (đa số {top_n}/{len(vals)} lượt)")
            else:
                notes.append(f"{f}: các lượt OCR chia đều {sorted(set(vals))} -> null")
        for f in set(self.label_aliases.values()) - set(merged):
            if not any(f in n for n in notes):
                notes.append(f"{f}: không lấy được -> null")
        return merged, notes
 
    def identify_all(self, pdf_path) -> list:
        """Trả về DANH SÁCH model trong 1 file (một số sổ tay gộp nhiều model)."""
        stem = Path(pdf_path).stem
        for key, meta in self.model_map.items():
            if fold(key) in fold(stem):
                return meta if isinstance(meta, list) else [meta]
        return [self.identify(pdf_path)]
 
    # ---------- 7. SCRAPE ----------
    def scrape(self) -> list:
        out = []
        for path in self.discover():
            try:
                with pdfplumber.open(path) as pdf:
                    kind = self.detect_type(pdf)
                    pages = self.locate_pages(pdf)
                    if kind == "image" and self.ocr_consensus:
                        # OCR ở nhiều DPI -> lấy nhiều bộ dòng để đối chiếu
                        line_sets = []
                        for dpi in self.ocr_consensus:
                            self.ocr_dpi = dpi
                            line_sets.append(self.extract_lines(pdf, pages, kind))
                    else:
                        line_sets = [self.extract_lines(pdf, pages, kind)]
 
                for meta in self.identify_all(path):
                    # variant_key đặt theo TỪNG model trước khi parse
                    self.variant_key = meta.get("variant")
                    specs, notes = self._parse_consensus(line_sets)
                    if meta.get("unmapped"):
                        notes.insert(0, "CHƯA khai báo trong model_map "
                                        "(tên/category suy từ tên file)")
 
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