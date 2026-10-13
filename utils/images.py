"""Main product image of a model, read from the same official page as its specifications.

Replaces the 3D viewer of the project description (platform decision 2026-10-13): one official
image per model, stored as a URL together with the page it was found on. Rules:
- only the page in the row's `source_url` is read (brand VN site or official VN dealer);
- no image from a search engine, a news site or another model's page;
- a page with no recognisable product image gives None (null over fabrication).

Each brand has its own extractor because the sites mark the product image differently.
A brand without a specific rule falls back to the page's declared preview image
(og:image / twitter:image), which is the image the brand itself chose to represent the page.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

IMAGE_EXT = re.compile(r"\.(jpe?g|png|webp)(\?|#|$)", re.I)


def _src(tag) -> str | None:
    """Image URL of an <img>/<source>, preferring lazy-load attributes and the largest srcset entry."""
    for attr in ("data-src", "data-lazy-src", "data-original", "src"):
        v = tag.get(attr)
        if v and not v.startswith("data:"):
            return v.strip()
    for attr in ("data-srcset", "srcset"):
        v = tag.get(attr)
        if v:
            # "a.jpg 480w, b.jpg 1200w" -> the last (largest) candidate
            return v.split(",")[-1].strip().split(" ")[0]
    return None


def declared_preview(soup: BeautifulSoup) -> str | None:
    """og:image, twitter:image or a JSON-LD Product image, when the page declares one."""
    for attrs in ({"property": "og:image"}, {"name": "og:image"}, {"name": "twitter:image"},
                  {"property": "twitter:image"}):
        m = soup.find("meta", attrs=attrs)
        if m and (m.get("content") or "").strip():
            return m["content"].strip()
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "Product" and item.get("image"):
                img = item["image"]
                return img[0] if isinstance(img, list) else img if isinstance(img, str) else img.get("url")
    return None


# ---------------------------------------------------------------- brand rules

def _honda(soup, page_url, model_name):
    # Product viewer, two page templates: the first frame of the 360-degree view
    # (.canvas-image-360 > img), or the colour viewer's visible image (.motor-360-img > img).
    # The img.logo360 inside the same box is the model's wordmark, not the bike.
    img = (soup.select_one(".canvas-image-360 > img:not(.logo360)")
           or soup.select_one(".motor-360-container.show .motor-360-img > img:not(.logo360)")
           or soup.select_one(".motor-360-img > img:not(.logo360)"))
    return _src(img) if img else None


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _ducati(soup, page_url, model_name):
    # The model menu pairs each model page link with its product image and a full title
    # ("Multistrada V4 S"). Trims that share one page (Hypermotard 950 / RVE / SP) have one menu
    # entry each, so among the entries for this page take the title closest to the model name.
    path = urlparse(page_url).path.rstrip("/")
    want = _tokens(model_name)
    best, best_score = None, -1.0
    for li in soup.select("li.link"):
        a = li.find("a", href=True)
        img = li.select_one(".model-sheet img")
        if not (a and img) or urlparse(urljoin(page_url, a["href"])).path.rstrip("/") != path:
            continue
        title = li.select_one(".model-sheet .title")
        have = _tokens(title.get_text(" ") if title else img.get("alt", ""))
        # Jaccard overlap: an exact title wins over a shorter one contained in it
        score = len(want & have) / len(want | have) if want | have else 0.0
        if score > best_score:
            best, best_score = img, score
    return _src(best) if best else None


def _kawasaki(soup, page_url, model_name):
    # Studio photo of the selected colour, next to the 360 viewer. Pages whose 360 viewer loads
    # by script have none; then the first photo of the page's own gallery whose caption names
    # this model ("2026 NINJA 500"; the gallery can also hold related editions).
    img = soup.select_one(".productColorPhoto img")
    if img:
        return _src(img)
    want = _tokens(re.sub(r"SE", "", model_name, flags=re.I)) or _tokens(model_name)
    for img in soup.select(".carousel-item img"):
        if want and want <= _tokens(img.get("alt", "")):
            return _src(img)
    return None


def _royal_enfield(soup, page_url, model_name):
    # First studio shot of the colour carousel (frame 01 of the 360 view); the newer page
    # template has no carousel and shows the bike side-on in the specification hotspot block.
    img = soup.select_one(".bike-360-main img") or soup.select_one(".tech-spec__model__img img")
    return _src(img) if img else None


def _yamaha(soup, page_url, model_name):
    # colour picker: the active colour's studio shot (the drawer menu holds other models' images)
    img = soup.select_one(".block-color.active img") or soup.select_one(".block-color img")
    return _src(img) if img else None


def _wix_original(url: str) -> str:
    # ".../media/<id>~mv2.png/v1/fill/w_128,h_80,...,blur_2/file.png" -> ".../media/<id>~mv2.png"
    m = re.match(r"(https://static\.wixstatic\.com/media/[^/]+?~mv2\.(?:jpe?g|png|webp))", url, re.I)
    return m.group(1) if m else url


def _mforce(soup, page_url, model_name):
    # Wix store product page: first image of the product gallery, at its original size
    img = soup.select_one("[data-hook='main-media'] img")
    src = _src(img) if img else None
    return _wix_original(src) if src else None


def _harley(soup, page_url, model_name):
    # dealer page: the product cut-out carries the model name as alt text ("Breakout™");
    # the full-width banner versions are marked background-img--*
    want = _tokens(model_name)
    banner = None
    for img in soup.find_all("img"):
        if not want or not want <= _tokens(img.get("alt", "")):
            continue
        cls = " ".join(img.get("class") or [])
        if "background-img" in cls:
            banner = banner or (img if "desktop" in cls else None)
            continue
        return _src(img)
    return _src(banner) if banner else None


BRAND_RULES = {
    "honda": _honda,
    "ducati": _ducati,
    "kawasaki": _kawasaki,
    "royal_enfield": _royal_enfield,
    "yamaha": _yamaha,
    "harley_davidson": _harley,
    # MForce (official distributor) runs one Wix store for these five brands
    "benda": _mforce,
    "brixton": _mforce,
    "cfmoto": _mforce,
    "qj_motor": _mforce,
    "voge": _mforce,
}

# A declared preview that is the site's logo or a generic banner says nothing about the model.
GENERIC_PREVIEW = re.compile(r"logo|default|placeholder|favicon", re.I)


def extract_image(brand: str, html: str, page_url: str, model_name: str = "") -> tuple[str | None, str]:
    """Return (absolute image URL or None, rule used)."""
    soup = BeautifulSoup(html, "html.parser")
    rule = BRAND_RULES.get(brand)
    if rule:
        # no fallback: on these sites the declared preview is a logo or the same image for
        # every model, so a miss stays a miss
        found = rule(soup, page_url, model_name)
        return (urljoin(page_url, found), brand) if found else (None, "none")
    found = declared_preview(soup)
    if found and not GENERIC_PREVIEW.search(found):
        return urljoin(page_url, found), "declared_preview"
    return None, "none"
