"""Roadmap task 1: dump VN detail pages of sample models to logs/<brand>_<slug>_raw.html and
print the text around the keywords of the field we're checking, so a human can decide
whether the VN page publishes that field (crawl_gap.csv `vn_page_has_field`).

Usage: python scripts/fetch_samples.py
"""
from __future__ import annotations

import os
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import HARLEY_HEADERS, HEADERS, REQUEST_DELAY  # noqa: E402

# (brand, model, field, url, keyword regex)
SAMPLES = [
    ("ducati", "DesertX", "price_vnd", "https://ducativietnam.com/models/desertx", r"giá|vnđ|vnd|liên hệ|triệu"),
    ("ducati", "Scrambler Icon", "price_vnd", "https://ducativietnam.com/scrambler/icon", r"giá|vnđ|vnd|liên hệ|triệu"),
    ("bmw", "R 12 nineT", "price_vnd", "https://www.bmw-motorcycles.vn/vi/models/heritage/r12-ninet.html", r"giá|vnđ|vnd|liên hệ"),
    ("harley", "Fat Boy Gray Ghost", "price_vnd", "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1316/182880/flfbfatboygrayghost", r"giá|vnđ|vnd|liên hệ|price"),
    ("harley", "Street Glide Ultra", "price_vnd", "https://harleyvietnam.vn/vi/showroom/4/harley-davidson/3/motorcycles/1365/55247/2025flhxstreetglideultra", r"giá|vnđ|vnd|liên hệ|price"),
    ("bmw", "F 900 XR", "weight_kg,tank_liter,cylinders", "https://www.bmw-motorcycles.vn/vi/models/sport/f900xr.html", r"trọng lượng|bình xăng|nhiên liệu|xi[- ]?lanh|xy[- ]?lanh"),
    ("bmw", "R 1300 GS", "tank_liter", "https://www.bmw-motorcycles.vn/vi/models/adventure/r1300gs-2026.html", r"bình xăng|nhiên liệu|dung tích bình"),
    ("bmw", "F 450 GS", "cylinders", "https://www.bmw-motorcycles.vn/vi/models/adventure/f450gs-2026.html", r"xi[- ]?lanh|xy[- ]?lanh|động cơ|cylinder"),
    ("bmw", "R 12 G/S", "cylinders", "https://www.bmw-motorcycles.vn/vi/models/heritage/r12gs.html", r"xi[- ]?lanh|xy[- ]?lanh|boxer|động cơ"),
    ("cfmoto", "CFMOTO 450SR", "seat_height_mm", "https://www.mforcevn.com/product-page/cfmoto-450srs", r"chiều cao yên|yên xe|seat"),
    ("kawasaki", "Z900RS SE", "weight_kg", "https://www.kawasaki-motors.vn/vi-vn/xe-mo-to/z/retro-sport/z900rs/2026-z900rs-se", r"trọng lượng|khối lượng|weight"),
    ("royal_enfield", "Classic 350", "specs", "https://www.royalenfield.com/vn/vi/motorcycles/classic-350/", r"\.pdf|thông số|specification"),
]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def main() -> None:
    os.makedirs("logs", exist_ok=True)
    s = requests.Session()
    for brand, model, field, url, kw in SAMPLES:
        time.sleep(REQUEST_DELAY)
        headers = HARLEY_HEADERS if brand == "harley" else HEADERS
        try:
            r = s.get(url, headers=headers, timeout=30)
            status = r.status_code
            html = r.text
        except Exception as e:  # noqa: BLE001
            print(f"\n### {brand} | {model} | {field}\n  FETCH ERROR {e}")
            continue
        path = f"logs/{slug(brand)}_{slug(model)}_raw.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
        text = re.sub(r"\s+", " ", text)
        print(f"\n### {brand} | {model} | {field} | HTTP {status} | {len(html)} bytes -> {path}")
        if r.url != url:
            print(f"  redirected to {r.url}")
        hits = [m.start() for m in re.finditer(kw, text, flags=re.I)]
        if not hits:
            print("  (no keyword hits in static HTML — may be JS-rendered)")
        shown = -10**9
        for h in hits:
            if h - shown < 120:
                continue
            shown = h
            print("  ..." + text[max(0, h - 60): h + 120] + "...")
            if h == hits[-1] or len([x for x in hits if x <= h]) >= 6:
                break
        if field == "specs":
            for m in re.findall(r"https?://[^\"'\s>]+\.pdf", html, flags=re.I)[:5]:
                print("  pdf:", m)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
