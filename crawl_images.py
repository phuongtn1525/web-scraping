"""Crawl one official product image per model (replaces the 3D viewer; platform decision 2026-10-13).

For every row of the canonical table, reads the row's own `source_url` page (the official page the
specifications came from), takes the main product image with `utils.images.extract_image`, and
checks that the image can be loaded from another site (hotlinking), since the platform shows it
by URL. Run after `build_canonical.py`; `build_canonical.py` then merges the result.

  python crawl_images.py                      # all brands
  python crawl_images.py --only honda bmw     # these brands; rows of other brands are kept

Output: data/images.csv  (brand, model_name, model_key, image_url, image_source_url, rule,
        image_status, http_status, content_type, checked_at)
image_status: ok | hotlink_blocked (image exists but refuses a foreign Referer) | shared_image (the same
              image on several model pages: a site-wide picture, not the model) |
              broken (the URL does not return an image) | none (no product image on the page) |
              page_error (the page itself could not be read)
"""
import argparse
import sys
import time
from datetime import date

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config.settings import HEADERS, REQUEST_DELAY
from utils.images import extract_image

CANONICAL_CSV = "data/canonical_master.csv"
OUT_CSV = "data/images.csv"
FOREIGN_REFERER = "https://elarus-platform.example/"   # stands in for the platform's own domain
COLS = ["brand", "model_name", "model_key", "image_url", "image_source_url", "rule",
        "image_status", "http_status", "content_type", "checked_at"]


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(total=3, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503])
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s


# Leading bytes of the image formats in use, for servers that send no content-type
# (Ducati Asia Pacific serves its .webp files without one).
IMAGE_MAGIC = ((b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"))


def _image_type(r: requests.Response) -> str:
    """content-type when it names an image, else the type read from the first bytes."""
    ctype = r.headers.get("content-type", "")
    if ctype.startswith("image/") or r.status_code != 200 or ctype:
        return ctype
    head = next(r.iter_content(16), b"")
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return next((t for magic, t in IMAGE_MAGIC if head.startswith(magic)), "")


def check_image(s: requests.Session, url: str) -> tuple[str, int | None, str | None]:
    """Load the image as a browser on another site would (foreign Referer)."""
    hdr = {"User-Agent": HEADERS["User-Agent"], "Referer": FOREIGN_REFERER,
           "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
    try:
        r = s.get(url, headers=hdr, timeout=25, stream=True)
        ctype = _image_type(r)
        r.close()
        if r.status_code == 200 and ctype.startswith("image/"):
            return "ok", r.status_code, ctype
        # does it work without the foreign Referer? then the site blocks hotlinking
        r2 = s.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=25, stream=True)
        ctype2 = _image_type(r2)
        r2.close()
        if r2.status_code == 200 and ctype2.startswith("image/"):
            return "hotlink_blocked", r.status_code, ctype
        return "broken", r.status_code, ctype
    except requests.RequestException:
        return "broken", None, None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="brand values as in canonical (e.g. honda harley_davidson)")
    args = ap.parse_args()

    canon = pd.read_csv(CANONICAL_CSV)
    rows = canon if not args.only else canon[canon["brand"].isin(args.only)]
    if rows.empty:
        print("no rows for", args.only)
        return 1

    s = session()
    pages: dict[str, str | None] = {}
    out = []
    for _, r in rows.iterrows():
        url = r["source_url"]
        if url not in pages:
            time.sleep(REQUEST_DELAY)
            try:
                resp = s.get(url, timeout=25)
                resp.raise_for_status()
                resp.encoding = "utf-8"
                pages[url] = resp.text
            except requests.RequestException as exc:
                print(f"  [{r['brand']}] page error {url}: {exc}")
                pages[url] = None
        html = pages[url]
        rec = {"brand": r["brand"], "model_name": r["model_name"], "model_key": r["model_key"],
               "image_source_url": url, "checked_at": str(date.today())}
        if html is None:
            rec.update(image_url=None, rule="none", image_status="page_error")
        else:
            img, rule = extract_image(r["brand"], html, url, r["model_name"])
            rec.update(image_url=img, rule=rule)
            if img:
                status, code, ctype = check_image(s, img)
                rec.update(image_status=status, http_status=code, content_type=ctype)
            else:
                rec.update(image_status="none")
        print(f"  [{rec['brand']}] {rec['model_name']}: {rec['image_status']} ({rec['rule']})")
        out.append(rec)

    new = pd.DataFrame(out, columns=COLS)
    # One image on several different model pages is a site-wide picture (logo, banner), not the
    # model's own image. Trims that share one page may share its image; different pages may not.
    # One exception: an old model page that now shows its successor (the distributor reused the
    # page) - the image then belongs to the model still on sale, and only that row keeps it.
    status = canon.set_index(["brand", "model_key"])["model_status"]
    new["_on_sale"] = [status.get((b, k)) == "continued" for b, k in zip(new["brand"], new["model_key"])]
    for img, g in new.dropna(subset=["image_url"]).groupby("image_url"):
        if g["image_source_url"].nunique() < 2:
            continue
        keep_pages = g.loc[g["_on_sale"], "image_source_url"].unique()
        keep = g["image_source_url"].eq(keep_pages[0]) if len(keep_pages) == 1 else pd.Series(False, index=g.index)
        new.loc[g.index[~keep.values], "image_status"] = "shared_image"
    new = new.drop(columns="_on_sale")
    try:
        old = pd.read_csv(OUT_CSV)
        old = old[~old["brand"].isin(new["brand"].unique())]
        new = pd.concat([old, new], ignore_index=True)
    except FileNotFoundError:
        pass
    new = new.sort_values(["brand", "model_key"])
    new.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    summary = new.groupby("brand")["image_status"].value_counts().unstack(fill_value=0)
    print("\n", summary.to_string())
    print(f"\nWrote {OUT_CSV}: {len(new)} rows, {int((new.image_status == 'ok').sum())} usable images")
    return 0


if __name__ == "__main__":
    sys.exit(main())
