
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

# ---- chỉnh 2 đường dẫn này cho khớp scraper ----
CRAWL_DIR = Path(__file__).resolve().parent / "data/raw"   # nơi chứa file lẻ từng hãng
OUT = Path(__file__).resolve().parent / "price_history.csv"

# file bị loại: bản snapshot-1-mốc trùng với bản time-series, và hãng ngoài scope
SKIP_FILES = {"moto_guzzi.csv", "royal_enfield.csv"}

PRICE_MIN, PRICE_MAX = 30_000_000, 3_000_000_000

# map cột availability/status thô -> price_status chuẩn của dự án
STATUS_MAP = {
    "available": "official_listed",
    "listed": "official_listed",
    "in_stock": "official_listed",
    "contact": "on_request",
    "on_request": "on_request",
    "call": "on_request",
    "sold_out": "on_request",
}


def norm_status(row: pd.Series) -> str:
    # ưu tiên cột price_status nếu file có, không thì suy từ availability
    for col in ("price_status", "availability"):
        v = row.get(col)
        if pd.notna(v):
            key = str(v).strip().lower()
            if key in STATUS_MAP:
                return STATUS_MAP[key]
    return "official_listed" if pd.notna(row.get("price_vnd")) else "undetermined"


def pick_price_url(row: pd.Series) -> str | None:
    for col in ("price_source_url", "source_url", "url"):
        v = row.get(col)
        if pd.notna(v) and str(v).strip():
            return str(v).strip()
    return None


def main() -> int:
    if not CRAWL_DIR.exists():
        print(f"ERROR: không thấy thư mục {CRAWL_DIR}")
        return 1

    files = sorted(p for p in CRAWL_DIR.glob("*.csv") if p.name not in SKIP_FILES)
    if not files:
        print(f"ERROR: {CRAWL_DIR} không có file .csv nào (sau khi loại {SKIP_FILES})")
        return 1

    print(f"Gộp {len(files)} file từ {CRAWL_DIR.name}/  (bỏ qua: {sorted(SKIP_FILES)})\n")

    frames = []
    for f in files:
        df = pd.read_csv(f)
        need = {"brand", "model_name", "scraped_at", "price_vnd"}
        miss = need - {c.lower() for c in df.columns}
        if miss:
            print(f"  ! {f.name}: thiếu cột {miss} -> bỏ")
            continue

        df["observed_at"] = pd.to_datetime(df["scraped_at"], errors="coerce").dt.strftime("%Y-%m-%d")
        df["brand"] = df["brand"].astype(str).str.strip()
        df["model_name"] = df["model_name"].astype(str).str.strip()
        df["price_status"] = df.apply(norm_status, axis=1)
        df["source_url"] = df.apply(pick_price_url, axis=1)
        if "model_year" not in df.columns:
            df["model_year"] = np.nan

        out = df[["brand", "model_name", "model_year", "observed_at",
                  "price_vnd", "price_status", "source_url"]]
        n_dates = out["observed_at"].nunique()
        n_models = out["model_name"].nunique()
        print(f"  {f.stem:14s}: {n_models:3d} model x {n_dates:2d} mốc = {len(out):4d} dòng")
        frames.append(out)

    hist = pd.concat(frames, ignore_index=True)

    # dọn giá — 1 số file để chuỗi ('contact'...) trong cột price_vnd
    hist["price_vnd"] = pd.to_numeric(hist["price_vnd"], errors="coerce")
    hist["price_vnd"] = hist["price_vnd"].astype("Float64").round().astype("Int64")

    # NGOÀI DẢI -> null (giá hỏng thật)
    oor = hist["price_vnd"].notna() & (
        (hist["price_vnd"] < PRICE_MIN) | (hist["price_vnd"] > PRICE_MAX)
    )
    if oor.any():
        print(f"\n  ! null-hoá {int(oor.sum())} giá ngoài dải {PRICE_MIN:,}–{PRICE_MAX:,}")
        hist.loc[oor, "price_vnd"] = pd.NA

    # KHÔNG TRÒN NGHÌN -> GIỮ, chỉ gắn cờ price_is_odd để review
    # (giá niêm yết thường tròn nghìn; giá lẻ có thể do lỗi parse như Nightster,
    #  nhưng theo quyết định: giữ lại để không mất dữ liệu, chỉ đánh dấu)
    hist["price_is_odd"] = (hist["price_vnd"].notna() & (hist["price_vnd"] % 1000 != 0)).astype(bool)
    if hist["price_is_odd"].any():
        odd = hist.loc[hist["price_is_odd"], ["brand", "model_name"]].drop_duplicates()
        print(f"\n  ! {int(hist['price_is_odd'].sum())} quan sát giá lẻ (GIỮ + cờ price_is_odd):")
        for _, r in odd.iterrows():
            print(f"      {r['brand']}/{r['model_name']}")

    hist = hist.dropna(subset=["observed_at"])
    # 1 xe 1 ngày chỉ giữ 1 quan sát (crawl trùng ngày -> lấy bản cuối)
    hist = hist.drop_duplicates(["brand", "model_name", "model_year", "observed_at"], keep="last")
    hist = hist.sort_values(["brand", "model_name", "observed_at"])
    hist = hist[["brand", "model_name", "model_year", "observed_at",
                 "price_vnd", "price_status", "price_is_odd", "source_url"]]

    hist.to_csv(OUT, index=False)

    # ---- tóm tắt ----
    changed = hist.groupby(["brand", "model_name"])["price_vnd"].nunique()
    n_changed = int((changed > 1).sum())
    print(f"\n>>> {OUT.name}: {len(hist)} quan sát")
    print(f"    {hist['model_name'].nunique()} model | "
          f"{hist['observed_at'].nunique()} mốc thời gian "
          f"({hist['observed_at'].min()} → {hist['observed_at'].max()})")
    print(f"    {n_changed} model có thay đổi giá trong kỳ")
    if n_changed:
        print("    xe đổi giá:")
        for (b, m), n in changed[changed > 1].items():
            sub = hist[(hist.brand == b) & (hist.model_name == m)].dropna(subset=["price_vnd"])
            print(f"      {b}/{m}: {sub['price_vnd'].min():,} → {sub['price_vnd'].max():,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())