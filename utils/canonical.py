import re

import numpy as np
import pandas as pd

YEAR_RE = re.compile(r"\b(201[5-9]|202[0-7])\b")
FOREIGN_HINT = re.compile(r"australia|india|_au|_in\b", re.I)

# Vocab seen on disk across brands: ducati/qjmotor embed this literally in price_vnd
# (no separate price_status column); cfmoto/harley use their own price_status column instead.
CONTACT_STRINGS = {"contact", "lien he", "liên hệ"}
NOT_LISTED_STATUS_VALUES = {"contact", "not_listed"}

SANITY_RANGES = {
    "displacement_cc": (50, 2600), "weight_kg": (100, 460),
    "tank_liter": (5, 35), "seat_height_mm": (600, 950),
    "horsepower_hp": (5, 350), "torque_nm": (5, 250), "cylinders": (1, 6),
}


def extract_year(name: str):
    """Trả về (year|None, name_đã_bỏ_năm)."""
    m = YEAR_RE.search(str(name))
    if not m:
        return None, str(name).strip()
    year = int(m.group(1))
    cleaned = YEAR_RE.sub("", str(name))
    cleaned = re.sub(r"\s*-\s*$", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -")
    return year, cleaned


def model_key(name: str) -> str:
    """Khóa dedup: bỏ dấu cách/ký tự đặc biệt, lowercase. '+' is spelt out so that
    Ducati Monster and Monster+ get different keys (the platform slug does the same)."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower().replace("+", "plus"))


def norm_price(row):
    """2-state price classifier (official_listed / on_request). Unchanged behavior —
    kept only so normalize_schema.py's crawl-only output never changes.
    For the crawl+PDF reconciliation pipeline use classify_price_tristate instead."""
    raw = row["price_vnd"]
    num = pd.to_numeric(raw, errors="coerce")
    existing = str(row.get("price_status", "")).lower()
    if pd.notna(num):
        return num, "official_listed"
    if str(raw).strip().lower() in ("contact", "lien he", "liên hệ") or existing == "not_listed":
        return np.nan, "on_request"
    return np.nan, np.nan


def classify_price_tristate(price_vnd, price_status=None):
    """3-state price classifier: official_listed / on_request / undetermined.

    Precedence (highest first):
      1. explicit price_status in {"contact","not_listed"} -> on_request, price forced NaN
         even if price_vnd looks numeric (harley/cfmoto keep a stale number alongside an
         explicit non-listed status - the status wins).
      2. price_vnd parses numeric -> official_listed.
      3. price_vnd raw string is a known contact phrase -> on_request (ducati/qjmotor have
         no price_status column at all, "contact" is embedded directly in price_vnd).
      4. else -> undetermined (no signal either way - e.g. PDF-only rows, which never carry
         price data, or a crawl row that's simply missing price with no contact marker).
    """
    status = str(price_status).strip().lower() if price_status is not None and pd.notna(price_status) else ""
    if status in NOT_LISTED_STATUS_VALUES:
        return np.nan, "on_request"
    num = pd.to_numeric(price_vnd, errors="coerce")
    if pd.notna(num):
        return float(num), "official_listed"
    raw = str(price_vnd).strip().lower()
    if raw in CONTACT_STRINGS:
        return np.nan, "on_request"
    return np.nan, "undetermined"


def foreign_market_flags(spec_source, spec_source_market, pdf_url="", src_url=""):
    """Per-row foreign-spec heuristic, extracted from normalize_schema.py's main().
    Returns (spec_is_foreign: bool, spec_source_market: str|None)."""
    market = str(spec_source_market or "").upper()
    hint = bool(FOREIGN_HINT.search(f"{pdf_url} {src_url}"))
    is_foreign = hint or market in {"IN", "AU", "EU", "US", "GLOBAL"} \
        or str(spec_source) == "official_foreign_fallback"
    if "australia" in str(pdf_url).lower():
        market = "AU"
    elif "india" in str(pdf_url).lower():
        market = "IN"
    return is_foreign, (market or None)


def flag_price(price_vnd) -> pd.Series:
    p = pd.to_numeric(price_vnd, errors="coerce")
    return p.notna() & (p % 10000 != 0)


def flag_torque(torque_nm, displacement_cc) -> pd.Series:
    ratio = pd.to_numeric(torque_nm, errors="coerce") / pd.to_numeric(displacement_cc, errors="coerce")
    return ratio > 0.15


def flag_range(seat_height_mm, weight_kg) -> pd.Series:
    seat = pd.to_numeric(seat_height_mm, errors="coerce")
    wt = pd.to_numeric(weight_kg, errors="coerce")
    lo, hi = SANITY_RANGES["seat_height_mm"]
    wlo, whi = SANITY_RANGES["weight_kg"]
    return ~seat.between(lo, hi) | ~wt.between(wlo, whi)
