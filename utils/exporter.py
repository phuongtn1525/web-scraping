import pandas as pd
import os
from utils.logger import get_logger

logger = get_logger(__name__)


def save_to_csv(data: list[dict], filename: str, folder: str = "data/raw") -> str:
    os.makedirs(folder, exist_ok=True)
    df   = pd.DataFrame(data)
    path = os.path.join(folder, filename)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    logger.info(f"Saved {len(df)} rows → {path}")
    return path


def merge_all_brands(folder: str = "data/raw", output: str = "data/processed/all_motorcycles.csv") -> str:
    os.makedirs("data/processed", exist_ok=True)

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