"""Before/after source coverage per brand x field (Roadmap task 6).

Usage:
    python scripts/coverage_diff.py [before_csv] [after_csv] [out_csv]

Defaults: reports/coverage_before.csv (pre-PDF-cut archive) vs reports/coverage_after.csv
(crawl-only canonical) -> reports/coverage_diff.csv. Both inputs come from
scripts/source_coverage.py.

The two datasets use different source vocabularies, so counts are grouped:
  before: crawl (VN or foreign page reached by crawl), foreign_fallback, pdf (local PDF file),
          estimated (price estimate)  -- pdf/estimated are what the cut removed
  after : vn (oem_vn + dealer_vn), oem_web_pdf, foreign (oem_foreign + static_fallback)
"""
from __future__ import annotations

import os
import sys

import pandas as pd

DEFAULT_BEFORE = "reports/coverage_before.csv"
DEFAULT_AFTER = "reports/coverage_after.csv"
DEFAULT_OUT = "reports/coverage_diff.csv"

BEFORE_GROUPS = {"crawl": ["crawl"], "foreign_fallback": ["foreign_fallback"],
                 "local_pdf": ["pdf"], "estimated": ["estimated"]}
AFTER_GROUPS = {"vn": ["oem_vn", "dealer_vn"], "oem_web_pdf": ["oem_web_pdf"],
                "foreign": ["oem_foreign", "static_fallback"]}


def _grouped(cov: pd.DataFrame, groups: dict, suffix: str) -> pd.DataFrame:
    out = cov[["brand", "field", "rows", "non_null", "pct_non_null"]].copy()
    for g, srcs in groups.items():
        cols = [f"n_{s}" for s in srcs if f"n_{s}" in cov]
        out[f"n_{g}"] = cov[cols].sum(axis=1).astype(int) if cols else 0
    return out.set_index(["brand", "field"]).add_suffix(suffix)


def diff(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    d = _grouped(before, BEFORE_GROUPS, "_before").join(
        _grouped(after, AFTER_GROUPS, "_after"), how="outer")
    d["delta_non_null"] = d["non_null_after"].fillna(0) - d["non_null_before"].fillna(0)
    d["delta_pct_non_null"] = (d["pct_non_null_after"].fillna(0) - d["pct_non_null_before"].fillna(0)).round(1)

    def status(r):
        if pd.isna(r["rows_before"]):
            return "brand_new"
        if pd.isna(r["rows_after"]):
            return "brand_removed"
        if r["delta_pct_non_null"] > 0:
            return "gained"
        if r["delta_pct_non_null"] < 0:
            return "lost"
        return "same"
    d["change"] = d.apply(status, axis=1)
    d = d.reset_index()
    order = {"ALL": 0}
    d["_o"] = d["brand"].map(lambda b: order.get(b, 1))
    return d.sort_values(["_o", "brand"], kind="stable").drop(columns="_o")


def main(before_path=DEFAULT_BEFORE, after_path=DEFAULT_AFTER, out_path=DEFAULT_OUT) -> None:
    before = pd.read_csv(before_path, encoding="utf-8-sig")
    after = pd.read_csv(after_path, encoding="utf-8-sig")
    d = diff(before, after)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    d.to_csv(out_path, index=False, encoding="utf-8-sig")

    print(f"{before_path} vs {after_path} -> {out_path} ({len(d)} rows)")
    print("\nALL brands:")
    cols = ["field", "non_null_before", "n_crawl_before", "n_local_pdf_before", "non_null_after",
            "n_vn_after", "n_oem_web_pdf_after", "n_foreign_after", "delta_pct_non_null"]
    print(d[d.brand == "ALL"][cols].to_string(index=False))
    moved = d[(d.brand != "ALL") & (d.change != "same")]
    print(f"\nbrand x field cells that changed: {len(moved)}")
    print(moved[["brand", "field", "pct_non_null_before", "pct_non_null_after", "change"]].to_string(index=False))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:4])
