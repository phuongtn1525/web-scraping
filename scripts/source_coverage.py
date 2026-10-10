"""Per-brand x per-field source coverage of a canonical master CSV.

Usage:
    python scripts/source_coverage.py [canonical_csv] [out_csv]

Defaults read the pre-PDF-cut archive and write reports/coverage_before.csv. Roadmap task 6
reruns it on the new data/canonical_master.csv with out_csv=reports/coverage_after.csv, then
scripts/coverage_diff.py compares the two.

Output columns: brand, field, rows, non_null, pct_non_null, and for every source value seen
in `<field>_source` a pair `n_<source>` / `pct_<source>` (percent of all rows of that brand).
The four legacy sources crawl/pdf/foreign_fallback/estimated are always present. Spec fields
also get n_/pct_crawl_foreign: rows whose source says `crawl` but `spec_is_foreign` is True
(foreign-market spec reached through a crawl, e.g. a fallback URL).

`weight_type` has no `_source` column of its own; it is paired with `weight_kg`, so it is
reported against `weight_kg_source`.
"""
from __future__ import annotations

import os
import sys

import pandas as pd

FIELDS = ["price_vnd", "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
          "weight_kg", "weight_type", "seat_height_mm", "tank_liter"]
SOURCE_COL = {"weight_type": "weight_kg_source"}
LEGACY_SOURCES = ["crawl", "pdf", "foreign_fallback", "estimated"]
BIG_CC = 200

DEFAULT_IN = "data/archive/canonical_master_pre_pdfcut_20261006.csv"
DEFAULT_OUT = "reports/coverage_before.csv"


def coverage(df: pd.DataFrame) -> pd.DataFrame:
    sources = list(LEGACY_SOURCES)
    for f in FIELDS:
        col = SOURCE_COL.get(f, f"{f}_source")
        if col in df.columns:
            sources += [s for s in df[col].dropna().unique() if s not in sources]
    foreign = df["spec_is_foreign"].fillna(False).astype(bool) if "spec_is_foreign" in df else None

    rows = []
    for brand, g in [("ALL", df)] + sorted(df.groupby("brand")):
        n = len(g)
        for f in FIELDS:
            col = SOURCE_COL.get(f, f"{f}_source")
            # a source label on an empty value (e.g. 'estimated' with price_vnd null) is not coverage
            src = g[col].where(g[f].notna()) if col in g.columns else pd.Series(index=g.index, dtype=object)
            nn = int(g[f].notna().sum())
            rec = dict(brand=brand, field=f, rows=n, non_null=nn,
                       pct_non_null=round(100 * nn / n, 1) if n else 0.0)
            for s in sources:
                k = int((src == s).sum())
                rec[f"n_{s}"] = k
                rec[f"pct_{s}"] = round(100 * k / n, 1) if n else 0.0
            # rows whose source label exists but value is null (e.g. price 'estimated')
            rec["n_labelled_but_null"] = int((g[col].notna() & g[f].isna()).sum()) if col in g.columns else 0
            if foreign is not None and f != "price_vnd":
                k = int(((src == "crawl") & foreign.loc[g.index]).sum())
                rec["n_crawl_foreign"] = k
                rec["pct_crawl_foreign"] = round(100 * k / n, 1) if n else 0.0
            rows.append(rec)
    return pd.DataFrame(rows)


def main(in_path: str = DEFAULT_IN, out_path: str = DEFAULT_OUT) -> None:
    df = pd.read_csv(in_path, encoding="utf-8-sig")
    cov = coverage(df)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    cov.to_csv(out_path, index=False, encoding="utf-8-sig")

    big = df[pd.to_numeric(df["displacement_cc"], errors="coerce") >= BIG_CC]
    tq = big["torque_nm"].notna()
    tq_src = big["torque_nm_source"].where(tq) if "torque_nm_source" in big else pd.Series(index=big.index, dtype=object)

    print(f"input : {in_path}")
    print(f"output: {out_path} ({len(cov)} rows)")
    print(f"total rows                         : {len(df)}")
    print(f"rows >= {BIG_CC}cc                       : {len(big)}")
    print(f"  with torque_nm non-null          : {int(tq.sum())}")
    for s, k in tq_src.value_counts().items():
        print(f"    torque_nm_source={s:<17}: {k}")
    if "spec_is_foreign" in big:   # pre-cut archive: 'crawl' also covered foreign-market specs
        vn = tq & (tq_src == "crawl") & ~big["spec_is_foreign"].fillna(False).astype(bool)
        print(f"  ... from crawl, VN-market spec   : {int(vn.sum())}")
    print()
    allrow = cov[cov.brand == "ALL"].set_index("field")
    srcs = [c[2:] for c in allrow.columns if c.startswith("n_") and c not in ("n_labelled_but_null", "n_crawl_foreign")]
    cols = ["non_null", "pct_non_null"] + [f"n_{s}" for s in srcs if allrow[f"n_{s}"].sum()]         + ["n_crawl_foreign", "n_labelled_but_null"]
    print(allrow[[c for c in cols if c in allrow.columns]].to_string())

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
