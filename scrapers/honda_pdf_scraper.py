
import re
import sys
import unicodedata
import pdfplumber
import pandas as pd

SPEC_KEYWORDS = {
    "displacement_cc": ["dung tich xy lanh", "dung tich xy-lanh", "dung tich xi-lanh"],
    "weight_kg":       ["khoi luong ban than", "trong luong khong tai",
                        "khoi luong", "trong luong"],
    "tank_liter":      ["dung tich binh xang", "dung tich"],
    "seat_height_mm":  ["do cao yen", "chieu cao yen"],
    "horsepower_hp":   ["cong suat toi da"],
    "torque_nm":       ["moment cuc dai", "mo-men xoan"],
}

FIELD_UNIT = {
    "displacement_cc": r"cm3|cc",
    "weight_kg":       r"kg",
    "tank_liter":      r"\bL\b|lít|lit",
    "seat_height_mm":  r"mm",
    "horsepower_hp":   r"kW|PS|HP",
    "torque_nm":       r"Nm|N\.m",
}

SANITY = {
    "displacement_cc": (50, 2600), "weight_kg": (100, 450),
    "tank_liter": (5, 35), "seat_height_mm": (600, 950),
    "horsepower_hp": (5, 350), "torque_nm": (5, 250),
}

# ---- PROFILE từng model: khai báo bằng DATA ----
PROFILES = {
    "CB350Hness.pdf": {
        "brand": "honda", "model_name": "CB350 H'ness", "model_year": None,
        "category": "naked", "variant_key": "CB350/D",     # bản bán ở VN
        "spec_source_market": "VN", "spec_is_foreign": False,
        "weight_type": "kerb",
    },
    "AfricaTwin-Base-2026.pdf": {
        "brand": "honda", "model_name": "Africa Twin - Bản Tiêu chuẩn", "model_year": 2026,
        "category": "adventure", "variant_key": "CRF1100A3",
        "spec_source_market": "VN", "spec_is_foreign": False,
        "weight_type": "kerb",
    },
    "AfricaTwin-AdventureSports-2026.pdf": {
        "brand": "honda", "model_name": "Africa Twin - Bản Adventure Sports", "model_year": 2026,
        "category": "adventure", "variant_key": "CRF1100D4",
        "spec_source_market": "VN", "spec_is_foreign": False,
        "weight_type": "kerb",
    },
}

VARIANT_RE = re.compile(r"\b(CB\d{3}[A-Z/]*|CRF\d{4}[A-Z0-9/]*)\b")


def _fold(s):
    """Khử dấu tiếng Việt để match label bất chấp cách viết."""
    s = str(s).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9\s/-]", " ", s.lower())


def locate_spec_pages(pdf):
    """LOCATE: tìm trang bảng thông số chính, rồi mở rộng sang trang kề cùng section."""
    anchor, section = [], []
    for i, page in enumerate(pdf.pages):
        f = _fold(page.extract_text() or "")
        if "thong so ky thuat" in f:
            section.append(i)
            if re.search(r"dung tich xy.?lanh", f):
                anchor.append(i)
    if not anchor:
        return []
    lo, hi = min(anchor) - 2, max(anchor) + 2      
    return [i for i in section if lo <= i <= hi]


def page_lines(page, mid_ratio=0.5, tol=4):
    """EXTRACT: tách nửa trái/phải, gom chữ thành dòng theo toạ độ y."""
    mid = page.width * mid_ratio
    out = []
    for lo, hi in [(0, mid), (mid, page.width)]:
        words = [w for w in page.extract_words() if lo <= w["x0"] < hi]
        words.sort(key=lambda w: (w["top"], w["x0"]))
        rows, cur, cur_top = [], [], None
        for w in words:
            if cur_top is None or abs(w["top"] - cur_top) <= tol:
                cur.append(w); cur_top = w["top"] if cur_top is None else cur_top
            else:
                rows.append(cur); cur, cur_top = [w], w["top"]
        if cur:
            rows.append(cur)
        out.append([" ".join(w["text"] for w in r) for r in rows])
    return out           


def collect_candidates(lines, field):
    """Thu mọi (variant, value) cho 1 field; label có thể xuống dòng."""
    kws = SPEC_KEYWORDS[field]
    unit = FIELD_UNIT[field]
    cands, armed, buf = [], False, ""
    for line in lines:
        f = _fold(line)
        if any(k in f for k in kws):
            armed, buf = True, line
        elif armed:
            buf = line                       
        else:
            continue
        # tìm 'số + đơn vị' trong dòng đang xét
        for m in re.finditer(rf"([\d][\d.,]*)\s*(?:{unit})", buf):
            val = m.group(1)
            head = buf[:m.start()]
            vm = VARIANT_RE.findall(head)
            cands.append((vm[-1] if vm else None, val))
        if cands and not VARIANT_RE.search(buf):
            armed = False                    
    return cands


def _num(s):
    """'1.084' -> 1084 ; '15,0' -> 15.0  (chuẩn số VN)."""
    s = str(s).strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):        # 1.084 = nghìn
        return float(s.replace(".", ""))
    return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)


def scrape(pdf_path, profile):
    with pdfplumber.open(pdf_path) as pdf:
        pages = locate_spec_pages(pdf)
        lines = []
        for i in pages:
            for half in page_lines(pdf.pages[i]):
                lines.extend(half)

    rec = {
        "brand": profile["brand"], "model_name": profile["model_name"],
        "model_year": profile["model_year"], "category": profile["category"],
        "price_vnd": None, "price_status": None,          # sổ tay không có giá
        "displacement_cc": None, "cylinders": None, "horsepower_hp": None,
        "torque_nm": None, "weight_kg": None, "weight_type": profile["weight_type"],
        "seat_height_mm": None, "tank_liter": None,
        "source": "pdf", "spec_source": "pdf_manual_vn",
        "spec_source_market": profile["spec_source_market"],
        "spec_is_foreign": profile["spec_is_foreign"],
        "source_url": pdf_path, "spec_pages": ",".join(str(p + 1) for p in pages),
    }

    notes = []
    vkey = profile["variant_key"]
    for field in SPEC_KEYWORDS:
        cands = collect_candidates(lines, field)
        if not cands:
            notes.append(f"{field}: không có trong sổ tay -> null")
            continue

        match = [v for var, v in cands if var and vkey.split("/")[0] in var]
        vals = match or [v for _, v in cands]
        uniq = sorted({_num(v) for v in vals})

        if len(uniq) == 1:
            val = uniq[0]
        elif match:
            val = _num(match[0])
            notes.append(f"{field}: chọn theo biến thể {vkey}")
        else:
            notes.append(f"{field}: mơ hồ {uniq} (nhiều biến thể) -> null")
            continue

        lo, hi = SANITY[field]
        if not (lo <= val <= hi):
            notes.append(f"{field}={val} ngoài khoảng -> null")
            continue
        rec[field] = val

    rec["pdf_notes"] = "; ".join(notes)
    return [rec]


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "CB350Hness.pdf"
    prof = PROFILES[path.split("/")[-1]]
    data = scrape(path, prof)
    print(f"=== {path} -> row canonical ===")
    for k, v in data[0].items():
        print(f"  {k:20s}: {v}")
    pd.DataFrame(data).to_csv("honda_pdf.csv", index=False, encoding="utf-8-sig")