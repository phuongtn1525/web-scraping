import os

import pandas as pd

from utils.logger import get_logger

logger = get_logger(__name__)


def save_to_csv(data: list[dict], filename: str, folder: str = "data/raw") -> str:
    """
    One-off export — OVERWRITES the given filename every time it's called.
    Kept for ad-hoc use (e.g. test_single.py debugging a single model),
    NOT for the main per-brand pipeline anymore — use append_history()
    for that so you don't lose previous crawls.
    """
    os.makedirs(folder, exist_ok=True)
    df   = pd.DataFrame(data)
    path = os.path.join(folder, filename)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    logger.info(f"Saved {len(df)} rows → {path}")
    return path


def append_history(
    data: list[dict],
    brand: str,
    folder: str = "data/raw",
    dedup_same_day: bool = True,
) -> str:

    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{brand}.csv")

    new_df = pd.DataFrame(data)

    if os.path.exists(path):
        old_df = pd.read_csv(path, encoding="utf-8-sig")
        combined = pd.concat([old_df, new_df], ignore_index=True)
    else:
        combined = new_df

    before = len(combined)
    if dedup_same_day and {"brand", "model_name", "scraped_at"}.issubset(combined.columns):
        combined = combined.drop_duplicates(
            subset=["brand", "model_name", "scraped_at"], keep="last"
        ).reset_index(drop=True)
        dropped = before - len(combined)
        if dropped:
            logger.info(f"[{brand}] Dropped {dropped} same-day duplicate row(s)")

    combined.to_csv(path, index=False, encoding="utf-8-sig")
    logger.info(f"[{brand}] +{len(new_df)} new rows → {len(combined)} total → {path}")
    return path


def latest_snapshot(source) -> pd.DataFrame:

    df = pd.read_csv(source, encoding="utf-8-sig") if isinstance(source, str) else source.copy()

    if "scraped_at" not in df.columns:
        logger.warning("latest_snapshot: no scraped_at column found, returning data as-is")
        return df

    df["scraped_at"] = pd.to_datetime(df["scraped_at"])
    latest = (
        df.sort_values("scraped_at")
          .groupby(["brand", "model_name"], as_index=False)
          .tail(1)
          .sort_values(["brand", "model_name"])
          .reset_index(drop=True)
    )
    return latest


def merge_all_brands(folder: str = "data/raw", output: str = "legacy/data/processed/all_motorcycles.csv") -> str:
    """Legacy (used only by legacy/main.py)."""
    os.makedirs(os.path.dirname(output), exist_ok=True)

    files = [
        f for f in os.listdir(folder)
        if f.endswith(".csv") and f != "all_motorcycles.csv"
    ]

    if not files:
        logger.warning("No CSV files found to merge.")
        return ""

    dfs = []
    for f in files:
        path = os.path.join(folder, f)
        df   = pd.read_csv(path, encoding="utf-8-sig")
        logger.info(f"Loaded {len(df)} rows from {f}")
        dfs.append(df)

    master = pd.concat(dfs, ignore_index=True)
    master.to_csv(output, index=False, encoding="utf-8-sig")
    logger.info(f"Master dataset: {len(master)} total rows → {output}")
    return output