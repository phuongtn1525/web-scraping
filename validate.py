"""QA gate for the canonical dataset (Roadmap task 5). Run before any export.

Errors (exit code 1):
  - <field>_source outside the allowed page types
  - an oem_foreign / static_fallback value without <field>_url
  - a price_vnd_estimate column exists
  - weight_kg without weight_type, or weight_type from a different source than weight_kg
  - a ≥200cc row without displacement_cc / is_big_displacement inconsistent with displacement_cc
  - duplicate (brand, model_key)
  - model_status not in {continued, discontinued}
  - image_url without image_source_url, or an image page outside the official VN sites
Warnings (reported, never fail):
  - identical price for clearly different displacement within a brand
  - price_is_odd

Writes reports/qa_report.csv (one row per finding).
Pipeline: allbrands.py → build_canonical.py → validate.py.

Usage: python validate.py [canonical_csv] [report_csv]
"""
import os
import sys

import pandas as pd

CANONICAL_CSV = "data/canonical_master.csv"
REPORT_CSV = "reports/qa_report.csv"

ALLOWED_SOURCES = {"oem_vn", "dealer_vn", "oem_web_pdf", "oem_foreign", "static_fallback"}
URL_REQUIRED_SOURCES = {"oem_foreign", "static_fallback"}
BIG_DISPLACEMENT_CC = 200
SAME_PRICE_MIN_CC_GAP = 50   # same rule as BaseScraper.warn_same_price

REPORT_COLS = ["level", "check", "brand", "model_name", "model_key", "field", "detail"]


def _finding(level, check, row=None, field="", detail=""):
    row = {} if row is None else row
    return {"level": level, "check": check, "brand": row.get("brand", ""),
            "model_name": row.get("model_name", ""), "model_key": row.get("model_key", ""),
            "field": field, "detail": detail}


def source_fields(df: pd.DataFrame) -> list[str]:
    return [c[:-len("_source")] for c in df.columns if c.endswith("_source") and c[:-len("_source")] in df]


def check_sources(df):
    out = []
    for f in source_fields(df):
        src, url_col = df[f"{f}_source"], f"{f}_url"
        bad = df[f].notna() & ~src.isin(ALLOWED_SOURCES)
        for _, r in df[bad].iterrows():
            out.append(_finding("error", "source_not_allowed", r, f, f"{f}_source={r[f'{f}_source']!r}"))
        need_url = df[f].notna() & src.isin(URL_REQUIRED_SOURCES)
        missing_url = need_url & (df[url_col].isna() if url_col in df else True)
        for _, r in df[missing_url].iterrows():
            out.append(_finding("error", "fallback_missing_url", r, f, f"{f}_source={r[f'{f}_source']}"))
    return out


def check_no_estimate(df):
    bad = [c for c in df.columns if c in ("price_vnd_estimate", "price_estimate_basis")]
    return [_finding("error", "estimate_column_present", field=c, detail="price estimates are not allowed")
            for c in bad]


def check_weight(df):
    out = []
    if "weight_kg" not in df:
        return out
    has_w = df["weight_kg"].notna()
    no_type = has_w & (df["weight_type"].isna() if "weight_type" in df else True)
    for _, r in df[no_type].iterrows():
        out.append(_finding("error", "weight_type_missing", r, "weight_type", f"weight_kg={r['weight_kg']}"))
    # weight_type has its own source only if a scraper labelled it separately; then it must match.
    if "weight_type_source" in df:
        for side in ("source", "url"):
            a, b = df.get(f"weight_type_{side}"), df.get(f"weight_kg_{side}")
            if a is None or b is None:
                continue
            diff = has_w & df["weight_type"].notna() & (a.fillna("") != b.fillna(""))
            for _, r in df[diff].iterrows():
                out.append(_finding("error", "weight_type_other_source", r, "weight_type",
                                    f"weight_type_{side}={r[f'weight_type_{side}']!r} vs "
                                    f"weight_kg_{side}={r[f'weight_kg_{side}']!r}"))
    return out


def check_displacement(df):
    out = []
    cc = pd.to_numeric(df["displacement_cc"], errors="coerce")
    big = df["is_big_displacement"].astype("string").str.lower().eq("true")
    for _, r in df[big & cc.isna()].iterrows():
        out.append(_finding("error", "big_displacement_missing_cc", r, "displacement_cc"))
    mismatch = cc.notna() & (big != (cc >= BIG_DISPLACEMENT_CC))
    for _, r in df[mismatch].iterrows():
        out.append(_finding("error", "is_big_displacement_inconsistent", r, "is_big_displacement",
                            f"displacement_cc={r['displacement_cc']} is_big_displacement={r['is_big_displacement']}"))
    for _, r in df[cc.isna() & ~big].iterrows():
        out.append(_finding("warning", "displacement_missing", r, "displacement_cc",
                            "size class unknown — excluded from ≥200cc analysis"))
    return out


def check_duplicates(df):
    dup = df.duplicated(["brand", "model_key"], keep=False)
    return [_finding("error", "duplicate_brand_model_key", r, "model_key", r["model_key"])
            for _, r in df[dup].iterrows()]


def check_model_status(df):
    if "model_status" not in df:
        return [_finding("error", "model_status_missing", field="model_status")]
    bad = ~df["model_status"].isin({"continued", "discontinued"})
    return [_finding("error", "model_status_invalid", r, "model_status", repr(r["model_status"]))
            for _, r in df[bad].iterrows()]


def check_images(df):
    """An image must name the official page it was read from (crawl_images.py)."""
    if "image_url" not in df:
        return []
    from build_canonical import page_type
    out = []
    no_page = df["image_url"].notna() & df["image_source_url"].isna()
    for _, r in df[no_page].iterrows():
        out.append(_finding("error", "image_missing_source", r, "image_url", r["image_url"]))
    off = df["image_source_url"].notna() & ~df["image_source_url"].map(page_type).isin({"oem_vn", "dealer_vn"})
    for _, r in df[off].iterrows():
        out.append(_finding("error", "image_source_not_allowed", r, "image_source_url", r["image_source_url"]))
    return out


def warn_same_price(df):
    out = []
    price = pd.to_numeric(df["price_vnd"], errors="coerce")
    cc = pd.to_numeric(df["displacement_cc"], errors="coerce")
    sub = df.assign(_p=price, _cc=cc).dropna(subset=["_p", "_cc"])
    for (brand, p), g in sub.groupby(["brand", "_p"]):
        if len(g) > 1 and g["_cc"].max() - g["_cc"].min() > SAME_PRICE_MIN_CC_GAP:
            names = ", ".join(f"{n} ({c:g}cc)" for n, c in zip(g["model_name"], g["_cc"]))
            for _, r in g.iterrows():
                out.append(_finding("warning", "same_price_diff_displacement", r, "price_vnd",
                                    f"{p:,.0f}: {names}"))
    return out


def warn_odd_price(df):
    odd = df["price_is_odd"].astype("string").str.lower().eq("true")
    return [_finding("warning", "price_is_odd", r, "price_vnd", f"{r['price_vnd']:,.0f}")
            for _, r in df[odd].iterrows()]


CHECKS = [check_sources, check_no_estimate, check_weight, check_displacement, check_duplicates,
          check_model_status, check_images, warn_same_price, warn_odd_price]


def main(canonical_path=CANONICAL_CSV, report_path=REPORT_CSV) -> int:
    df = pd.read_csv(canonical_path, encoding="utf-8-sig")
    findings = [f for check in CHECKS for f in check(df)]
    report = pd.DataFrame(findings, columns=REPORT_COLS)
    os.makedirs(os.path.dirname(report_path) or ".", exist_ok=True)
    report.to_csv(report_path, index=False, encoding="utf-8-sig")

    errors = report[report["level"] == "error"]
    warnings = report[report["level"] == "warning"]
    print(f"validate: {canonical_path} ({len(df)} rows) → {report_path}")
    print(f"  errors:   {len(errors)} {errors['check'].value_counts().to_dict()}")
    print(f"  warnings: {len(warnings)} {warnings['check'].value_counts().to_dict()}")
    for _, e in errors.head(20).iterrows():
        print(f"  ERROR {e['check']}: {e['brand']} / {e['model_name']} [{e['field']}] {e['detail']}")
    if len(errors):
        print("FAIL — fix the errors above before export.")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(*sys.argv[1:3]))
