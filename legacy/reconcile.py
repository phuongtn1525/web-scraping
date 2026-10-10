"""LEGACY crawl+local-PDF reconcile — violates the crawl-only integrity rules; replaced by
build_canonical.py. Kept for reference only; do not run or extend.
"""

import sys

import numpy as np
import pandas as pd

from utils.canonical import (
    SANITY_RANGES, classify_price_tristate, extract_year, flag_price,
    flag_range, flag_torque, foreign_market_flags, model_key,
)

CRAWL_MASTER = "data/master_models.csv"
PDF_MASTER = "data/raw/pdf/master_pdf.csv"
OUT_PATH = "data/canonical_master.csv"

# fields resolved between crawl/pdf with a companion <field>_source column
SPEC_FIELDS = [
    "category", "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "seat_height_mm", "tank_liter",
]
PROVENANCE_FIELDS = SPEC_FIELDS + ["price_vnd"]

CANONICAL_COLS = [
    "brand", "model_name", "model_name_raw", "model_year", "model_key",
    "category", "category_source",
    "displacement_cc", "displacement_cc_source",
    "cylinders", "cylinders_source",
    "horsepower_hp", "horsepower_hp_source",
    "torque_nm", "torque_nm_source",
    "weight_kg", "weight_kg_source", "weight_type",
    "seat_height_mm", "seat_height_mm_source",
    "tank_liter", "tank_liter_source",
    "price_vnd", "price_vnd_source", "price_status",
    "price_vnd_estimate", "price_estimate_basis",
    "spec_source", "spec_source_market", "spec_is_foreign",
    "source_url_crawl", "source_url_pdf",
    "scraped_at", "pdf_notes", "match_status",
    "flag_price", "flag_torque", "flag_range",
]

MIN_REGRESSION_N = 3
NN_MAX_CC_DIST = 150
CLIP_MIN, CLIP_MAX = 5_000_000, 2_000_000_000


def load(crawl_path, pdf_path):
    crawl = pd.read_csv(crawl_path, encoding="utf-8-sig")
    pdf = pd.read_csv(pdf_path, encoding="utf-8-sig")
    return crawl, pdf


def prep_crawl(crawl: pd.DataFrame) -> pd.DataFrame:
    crawl = crawl.copy()
    crawl["model_name_raw"] = crawl["model_name"]
    yr = crawl["model_name"].apply(extract_year)
    crawl["model_year"] = [y for y, _ in yr]
    crawl["model_name"] = [c for _, c in yr]
    crawl["model_key"] = crawl["model_name"].apply(model_key)
    # stash the ORIGINAL price_status before any merge/suffixing - it only ever
    # exists on the crawl side (PDF rows never set it), and it must outrank a
    # possibly-stale numeric price_vnd (harley/cfmoto vocab).
    crawl["price_status_raw"] = crawl.get("price_status")
    return crawl


def prep_pdf(pdf: pd.DataFrame) -> pd.DataFrame:
    pdf = pdf.copy()
    pdf["model_name_raw"] = pdf["model_name"]
    # PDF's own model_year (from model_map / filename-year fallback) is kept as-is -
    # it's authoritative. But unmapped rows derive model_name from the raw filename
    # stem, which often still has the year embedded in the text (e.g. "CB650R 2024"),
    # so model_key must strip it the same way crawl's does, or the two won't line up
    # even when they're clearly the same model.
    yr = pdf["model_name"].apply(extract_year)
    pdf["model_name"] = [c for _, c in yr]
    pdf["model_key"] = pdf["model_name"].apply(model_key)
    return pdf


def side_value(row, field, side):
    """Read `field` as it exists on `side`'s original data, robust to pandas' merge
    suffixing: a column only gets a _crawl/_pdf suffix if it existed in BOTH source
    frames (e.g. spec_source_market, source_url, price_status); columns unique to
    one frame (spec_source, pdf_notes, spec_pdf_url...) are never suffixed even in
    matched rows. Checking `row.index` membership (structural) rather than relying
    on a default-if-missing .get() is required - after pd.concat, a suffixed column
    exists for every row (NaN where its frame didn't produce it), so a value-based
    fallback would silently return NaN instead of falling through."""
    status = row.get("match_status")
    only_status = "crawl_only" if side == "crawl" else "pdf_only"
    other_status = "pdf_only" if side == "crawl" else "crawl_only"
    if status == other_status:
        return np.nan
    if status == only_status:
        return row.get(field)
    suffixed = f"{field}_{side}"
    return row.get(suffixed) if suffixed in row.index else row.get(field)


def pick_field(row, field, prefer_crawl_always=False):
    cv, pv = side_value(row, field, "crawl"), side_value(row, field, "pdf")
    if prefer_crawl_always:
        if pd.notna(cv):
            return cv, "crawl"
        if pd.notna(pv):
            return pv, "pdf"
        return np.nan, np.nan

    lo, hi = SANITY_RANGES.get(field, (None, None))

    def ok(v):
        if pd.isna(v):
            return False
        if lo is None:
            return True
        try:
            return lo <= float(v) <= hi
        except (TypeError, ValueError):
            return True  # non-numeric fields like "category" have no range to check
    cv_ok, pv_ok = ok(cv), ok(pv)
    if cv_ok:
        return cv, "crawl"
    if pv_ok:
        return pv, "pdf"
    if pd.notna(cv):
        return cv, "crawl"
    if pd.notna(pv):
        return pv, "pdf"
    return np.nan, np.nan


def build_matches(crawl: pd.DataFrame, pdf: pd.DataFrame) -> pd.DataFrame:
    """Join crawl and pdf rows by (brand, model_key, model_year).

    Most crawl scrapers never embed a model year in the name at all (model_year is
    NaN), while PDF model_map entries usually do assign one - so a plain 3-column
    outer merge would reject nearly every real match (NaN != 2022). Two passes:
      1. strict: brand+model_key+model_year, only where BOTH sides have a real year
         (disambiguates genuine multi-year variants of the same model name, e.g. a
         "S 1000 R 2022" vs "S 1000 R 2025" pair).
      2. loose: brand+model_key only, for whatever's left - but ONLY when there's
         exactly one remaining candidate on each side for that key, so an ambiguous
         group (e.g. two same-named crawl rows) is never guessed at; it's left
         unmatched instead, per the "degrade gracefully, don't guess" principle used
         for price estimation too.
    """
    crawl = crawl.reset_index(drop=True)
    pdf = pdf.reset_index(drop=True)
    crawl["_ci"] = crawl.index
    pdf["_pi"] = pdf.index

    strict_c = crawl[crawl.model_year.notna()]
    strict_p = pdf[pdf.model_year.notna()]
    pass1 = strict_c.merge(strict_p, on=["brand", "model_key", "model_year"],
                            how="inner", suffixes=("_crawl", "_pdf"))
    pass1 = pass1.drop_duplicates(subset=["_ci"]).drop_duplicates(subset=["_pi"])

    used_c, used_p = set(pass1["_ci"]), set(pass1["_pi"])
    rem_c = crawl[~crawl["_ci"].isin(used_c)]
    rem_p = pdf[~pdf["_pi"].isin(used_p)]

    c_counts = rem_c.groupby(["brand", "model_key"]).size()
    p_counts = rem_p.groupby(["brand", "model_key"]).size()
    eligible = set(c_counts[c_counts == 1].index) & set(p_counts[p_counts == 1].index)

    rem_c_elig = rem_c[rem_c.set_index(["brand", "model_key"]).index.isin(eligible)]
    rem_p_elig = rem_p[rem_p.set_index(["brand", "model_key"]).index.isin(eligible)]
    pass2 = rem_c_elig.merge(rem_p_elig, on=["brand", "model_key"], how="inner",
                              suffixes=("_crawl", "_pdf"))
    if len(pass2):
        pass2["model_year"] = pass2["model_year_crawl"].where(
            pass2["model_year_crawl"].notna(), pass2["model_year_pdf"])
        pass2 = pass2.drop(columns=["model_year_crawl", "model_year_pdf"])

    used_c |= set(pass2["_ci"]) if len(pass2) else set()
    used_p |= set(pass2["_pi"]) if len(pass2) else set()

    matched = pd.concat([pass1, pass2], ignore_index=True, sort=False)
    matched["match_status"] = "matched"

    crawl_only = crawl[~crawl["_ci"].isin(used_c)].copy()
    crawl_only["match_status"] = "crawl_only"

    pdf_only = pdf[~pdf["_pi"].isin(used_p)].copy()
    pdf_only["match_status"] = "pdf_only"

    merged = pd.concat([matched, crawl_only, pdf_only], ignore_index=True, sort=False)
    return merged.drop(columns=["_ci", "_pi"], errors="ignore")


def reconcile(crawl: pd.DataFrame, pdf: pd.DataFrame) -> pd.DataFrame:
    crawl = prep_crawl(crawl)
    pdf = prep_pdf(pdf)

    merged = build_matches(crawl, pdf)

    rows = []
    for _, row in merged.iterrows():
        rec = {"brand": row["brand"], "model_year": row["model_year"], "model_key": row["model_key"],
               "match_status": row["match_status"]}

        name, _ = pick_field(row, "model_name", prefer_crawl_always=True)
        raw_name, _ = pick_field(row, "model_name_raw", prefer_crawl_always=True)
        rec["model_name"] = name
        rec["model_name_raw"] = raw_name

        for field in PROVENANCE_FIELDS:
            prefer_crawl = field == "price_vnd"
            val, src = pick_field(row, field, prefer_crawl_always=prefer_crawl)
            rec[field] = val
            rec[f"{field}_source"] = src

        rec["weight_type"], _ = pick_field(row, "weight_type", prefer_crawl_always=True)

        price_status_raw = row.get("price_status_raw")
        price_vnd, price_status = classify_price_tristate(rec["price_vnd"], price_status_raw)
        rec["price_vnd"] = price_vnd
        rec["price_status"] = price_status
        if pd.isna(price_vnd):
            rec["price_vnd_source"] = np.nan

        crawl_spec_source = side_value(row, "spec_source_type", "crawl")
        pdf_spec_source = side_value(row, "spec_source", "pdf")
        rec["spec_source"] = crawl_spec_source if pd.notna(crawl_spec_source) else pdf_spec_source
        crawl_market = side_value(row, "spec_source_market", "crawl")
        pdf_market = side_value(row, "spec_source_market", "pdf")
        market = pdf_market if pd.notna(pdf_market) and rec.get("torque_nm_source") == "pdf" else crawl_market
        pdf_url = side_value(row, "spec_pdf_url", "crawl")
        pdf_url = "" if pd.isna(pdf_url) else pdf_url
        src_url = side_value(row, "spec_source_url", "crawl")
        src_url = "" if pd.isna(src_url) else src_url
        is_foreign, market = foreign_market_flags(rec["spec_source"], market, pdf_url, src_url)
        rec["spec_is_foreign"] = is_foreign
        rec["spec_source_market"] = market

        rec["source_url_crawl"] = side_value(row, "source_url", "crawl")
        rec["source_url_pdf"] = side_value(row, "source_url", "pdf")
        rec["pdf_notes"] = side_value(row, "pdf_notes", "pdf")
        scraped_at, _ = pick_field(row, "scraped_at", prefer_crawl_always=True)
        rec["scraped_at"] = scraped_at

        rows.append(rec)

    out = pd.DataFrame(rows)
    out["model_name_raw"] = out["model_name_raw"].fillna(out["model_name"])

    out["flag_price"] = flag_price(out["price_vnd"])
    out["flag_torque"] = flag_torque(out["torque_nm"], out["displacement_cc"])
    out["flag_range"] = flag_range(out["seat_height_mm"], out["weight_kg"])

    out["price_vnd_estimate"] = np.nan
    out["price_estimate_basis"] = ""
    for brand, idx in out.groupby("brand").groups.items():
        brand_df = out.loc[idx]
        for i in idx:
            row = out.loc[i]
            if row["price_status"] == "official_listed":
                continue
            est, basis = estimate_price(brand_df, row)
            out.at[i, "price_vnd_estimate"] = est
            out.at[i, "price_estimate_basis"] = basis
            if pd.notna(est):
                out.at[i, "price_vnd_source"] = "estimated"

    return out.reindex(columns=CANONICAL_COLS)


def estimate_price(brand_df: pd.DataFrame, target_row: pd.Series):
    """Estimate price for a non-official_listed row by analogy against other
    official_listed rows of the same brand, using displacement_cc. Prefers
    same-category references, falls back to whole-brand, and degrades to
    'leave blank' when there isn't enough signal to estimate responsibly."""
    if pd.isna(target_row.get("displacement_cc")):
        return np.nan, "no displacement_cc on this row - cannot estimate"

    refs_all = brand_df[
        (brand_df["price_status"] == "official_listed") & brand_df["displacement_cc"].notna()
    ]
    same_cat = refs_all[refs_all["category"] == target_row.get("category")]

    for pool, label in [(same_cat, "same-category"), (refs_all, "whole-brand")]:
        n = len(pool)
        if n == 0:
            continue
        cc = pool["displacement_cc"].to_numpy(dtype=float)
        price = pool["price_vnd"].to_numpy(dtype=float)
        target_cc = float(target_row["displacement_cc"])

        if n >= MIN_REGRESSION_N and cc.std() > 0:
            slope, intercept = np.polyfit(cc, price, 1)
            r2 = np.corrcoef(cc, price)[0, 1] ** 2
            est = slope * target_cc + intercept
            est = min(max(est, CLIP_MIN), CLIP_MAX)
            return est, f"regression ({label}): n={n}, cc={target_cc:.0f}, r2={r2:.2f}"

        j = int(np.argmin(np.abs(cc - target_cc)))
        dist = abs(cc[j] - target_cc)
        if dist <= NN_MAX_CC_DIST:
            est = min(max(price[j], CLIP_MIN), CLIP_MAX)
            ref_name = pool.iloc[j]["model_name"]
            return est, f"nearest-neighbor ({label}): matched {ref_name} (cc={cc[j]:.0f}) diff={dist:.0f}cc, n_pool={n}"

    return np.nan, f"insufficient references (n={len(refs_all)}) or no cc match within {NN_MAX_CC_DIST}cc - left blank"


def report(out: pd.DataFrame, crawl_n: int, pdf_n: int):
    print("=" * 60)
    print(f"Crawl: {crawl_n} dòng | PDF: {pdf_n} dòng -> {OUT_PATH} ({len(out)} dòng)")
    print("=" * 60)

    print("\n[Match status]")
    print(out.match_status.value_counts().to_string())

    print("\n[Giá - phân loại 3 trạng thái, theo hãng] (rà giá official 14 hãng)")
    print(out.groupby(["brand", "price_status"], dropna=False).size().unstack(fill_value=0).to_string())

    print("\n[Ước tính giá cho dòng chưa có giá chính thức]")
    need_est = out[out.price_status != "official_listed"]
    est = need_est[need_est.price_vnd_estimate.notna()]
    print(f"  {len(est)}/{len(need_est)} dòng chưa niêm yết có ước tính")
    for _, r in est.iterrows():
        print(f"    {r.brand:16s} {str(r.model_name)[:32]:32s} -> {r.price_vnd_estimate:,.0f} ({r.price_estimate_basis})")

    print("\n[Dòng cần review]")
    for flag, label in [("flag_price", "GIÁ nghi ngờ"),
                        ("flag_torque", "TORQUE nghi ngờ"),
                        ("flag_range", "SEAT/WEIGHT ngoài khoảng")]:
        sub = out[out[flag]]
        print(f"  {label}: {len(sub)}")
        for _, r in sub.iterrows():
            extra = r.price_vnd if flag == "flag_price" else (
                r.torque_nm if flag == "flag_torque" else f"seat={r.seat_height_mm},wt={r.weight_kg}")
            print(f"      {r.brand:16s} {str(r.model_name_raw)[:32]:32s} -> {extra}")

    print("\n[Provenance theo field]")
    for f in PROVENANCE_FIELDS:
        col = f"{f}_source"
        print(f"  {col}: {out[col].value_counts(dropna=False).to_dict()}")


def main(crawl_path=CRAWL_MASTER, pdf_path=PDF_MASTER):
    crawl, pdf = load(crawl_path, pdf_path)
    out = reconcile(crawl, pdf)
    out.to_csv(OUT_PATH, index=False, encoding="utf-8-sig")
    report(out, len(crawl), len(pdf))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    main(*(args if args else ()))
