import re
import sys
import pandas as pd
import numpy as np
        
from utils.canonical import FOREIGN_HINT, extract_year, model_key, norm_price

CANONICAL_COLS = [
    "brand", "model_name", "model_name_raw", "model_year", "model_key",
    "category", "price_vnd", "price_status",
    "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "weight_type", "seat_height_mm", "tank_liter",
    "spec_source", "spec_source_market", "spec_is_foreign", "spec_source_url",
    "price_source_url", "image_url", "source_url", "scraped_at",
    "flag_price", "flag_torque", "flag_range",
]


def main(path):
    df = pd.read_csv(path)
    n0 = len(df)

    df["model_name_raw"] = df["model_name"]
    yr = df["model_name"].apply(extract_year)
    df["model_year"] = [y for y, _ in yr]
    df["model_name"] = [c for _, c in yr]
    df["model_key"] = df["model_name"].apply(model_key)

    priced = df.apply(norm_price, axis=1, result_type="expand")
    df["price_vnd"] = priced[0]
    df["price_status"] = priced[1]

    df["spec_source"] = df.get("spec_source_type")
    df["spec_source_market"] = df.get("spec_source_market")
    pdf_url = df.get("spec_pdf_url").fillna("") if "spec_pdf_url" in df else ""
    src_url = df.get("spec_source_url").fillna("") if "spec_source_url" in df else ""
    market = df["spec_source_market"].fillna("").astype(str).str.upper()
    hint = (pdf_url.astype(str) + " " + src_url.astype(str)).str.contains(FOREIGN_HINT)
    df["spec_is_foreign"] = hint | market.isin(["IN", "AU", "EU", "US", "GLOBAL"]) \
        | (df["spec_source"].astype(str) == "official_foreign_fallback")
    au = pdf_url.astype(str).str.contains("australia", case=False)
    inx = pdf_url.astype(str).str.contains("india", case=False)
    df.loc[au, "spec_source_market"] = "AU"
    df.loc[inx, "spec_source_market"] = "IN"
    df["spec_source_url"] = src_url if isinstance(src_url, pd.Series) else df.get("spec_source_url")

    for c in ["source_url", "spec_source_url", "price_source_url", "image_url"]:
        if c in df:
            df[c] = df[c].astype(str).str.strip().replace("nan", np.nan)
    df["weight_type"] = df.get("weight_type").fillna("unknown") if "weight_type" in df else "unknown"

    p = pd.to_numeric(df["price_vnd"], errors="coerce")
    df["flag_price"] = p.notna() & (p % 10000 != 0)                   
    ratio = pd.to_numeric(df["torque_nm"], errors="coerce") / pd.to_numeric(df["displacement_cc"], errors="coerce")
    df["flag_torque"] = ratio > 0.15                                  
    seat = pd.to_numeric(df["seat_height_mm"], errors="coerce")
    wt = pd.to_numeric(df["weight_kg"], errors="coerce")
    df["flag_range"] = ~seat.between(600, 950) | ~wt.between(100, 450)

    out = df.reindex(columns=CANONICAL_COLS)
    out.to_csv("canonical_models.csv", index=False, encoding="utf-8-sig")

    print("=" * 60)
    print(f"Input: {path} | {n0} dòng -> canonical_models.csv")
    print("=" * 60)
    print("\n[Giá]")
    print(out.price_status.value_counts(dropna=False).to_string())
    print(f"  có model_year: {out.model_year.notna().sum()}/{n0}")

    print("\n[Trùng model sau khi có model_year] (brand+model_key+model_year)")
    dup = out.groupby(["brand", "model_key", "model_year"], dropna=False).size()
    dup = dup[dup > 1]
    print(f"  nhóm trùng thật: {len(dup)}")
    if len(dup):
        print(dup.to_string())

    print("\n[Near-duplicate: cùng model, khác/thiếu năm - cần gộp thủ công?]")
    near = out.groupby(["brand", "model_key"]).filter(lambda g: len(g) > 1)
    for (b, k), g in near.groupby(["brand", "model_key"]):
        names = " | ".join(f"{r.model_name_raw}(yr={r.model_year})" for _, r in g.iterrows())
        print(f"  {b}: {names}")

    print("\n[Dòng cần review]")
    for flag, label in [("flag_price", "GIÁ nghi ngờ"),
                        ("flag_torque", "TORQUE nghi ngờ"),
                        ("flag_range", "SEAT/WEIGHT ngoài khoảng")]:
        sub = out[out[flag]]
        print(f"  {label}: {len(sub)}")
        for _, r in sub.iterrows():
            extra = r.price_vnd if flag == "flag_price" else (
                r.torque_nm if flag == "flag_torque" else f"seat={r.seat_height_mm},wt={r.weight_kg}")
            print(f"      {r.brand:16s} {r.model_name_raw:32s} -> {extra}")

    print("\n[Spec foreign đã gắn cờ]")
    fo = out[out.spec_is_foreign][["brand", "model_name_raw", "spec_source_market"]]
    print(f"  {len(fo)} dòng")
    print(fo.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "master_models.csv")