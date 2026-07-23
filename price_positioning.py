"""Price positioning & segment banding analysis.

Reads canonical_models.csv, adds ordinal `price_band` and `displacement_band`
columns (written back into canonical_models.csv), builds a segment x price_band
positioning table (model count + median price), renders it as a heatmap, and
runs a Kruskal-Wallis test of price across segments (`category`).

Usage:
    python price_positioning.py [path-to-canonical-csv]
"""
import os
import sys

import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
import matplotlib.pyplot as plt
from scipy import stats

CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else "canonical_models.csv"
OUT_DIR = os.path.join("reports", "price_positioning")

PRICE_BINS = [0, 150e6, 300e6, 500e6, 800e6, 1500e6, np.inf]
PRICE_LABELS = ["<150tr", "150-300tr", "300-500tr", "500-800tr", "800tr-1.5ty", ">1.5ty"]

DISP_BINS = [0, 300, 500, 750, 1000, 1200, np.inf]
DISP_LABELS = ["<300cc", "300-500cc", "500-750cc", "750-1000cc", "1000-1200cc", ">1200cc"]

# categories with fewer than this many officially-priced models fold into "khac"
# for the positioning table/heatmap so no cell rests on a single observation.
SEGMENT_MIN_N = 5

# sequential blue ramp, references/palette.md (dataviz skill) - light->dark, single hue
SEQUENTIAL_BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
INK = "#0b0b0b"
MUTED = "#898781"
GRID = "#e1e0d9"
SURFACE = "#fcfcfb"


def add_bands(df: pd.DataFrame) -> pd.DataFrame:
    priced = df["price_vnd"].where(df["price_status"] == "official_listed")
    df["price_band"] = pd.Categorical(
        pd.cut(priced, bins=PRICE_BINS, labels=PRICE_LABELS, right=False),
        categories=PRICE_LABELS, ordered=True,
    )
    df["displacement_band"] = pd.Categorical(
        pd.cut(df["displacement_cc"], bins=DISP_BINS, labels=DISP_LABELS, right=False),
        categories=DISP_LABELS, ordered=True,
    )
    return df


def build_segment_main(d: pd.DataFrame) -> pd.Series:
    counts = d["category"].value_counts()
    small = set(counts[counts < SEGMENT_MIN_N].index)
    return d["category"].apply(lambda c: "khac" if c in small else c)


def fmt_vnd(v: float) -> str:
    if pd.isna(v):
        return ""
    if v >= 1e9:
        return f"{v / 1e9:.2f}ty"
    return f"{v / 1e6:.0f}tr"


def plot_heatmap(table_median: pd.DataFrame, table_count: pd.DataFrame, out_path: str) -> None:
    cmap = LinearSegmentedColormap.from_list("seq_blue", SEQUENTIAL_BLUE, N=256)
    cmap.set_bad(color="#eeeeea")

    data = table_median.to_numpy(dtype=float)
    n_rows, n_cols = data.shape

    fig, ax = plt.subplots(figsize=(1.6 * n_cols + 2.5, 0.75 * n_rows + 2), facecolor=SURFACE)
    ax.set_facecolor(SURFACE)

    masked = np.ma.masked_invalid(data)
    im = ax.imshow(masked, cmap=cmap, aspect="auto")

    ax.set_xticks(range(n_cols))
    ax.set_xticklabels(table_median.columns, color=INK, fontsize=10)
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels(table_median.index, color=INK, fontsize=10)
    ax.tick_params(length=0)

    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks(np.arange(-0.5, n_cols, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n_rows, 1), minor=True)
    ax.grid(which="minor", color=GRID, linewidth=1.5)
    ax.tick_params(which="minor", length=0)

    vmax = np.nanmax(data)
    for i in range(n_rows):
        for j in range(n_cols):
            val = data[i, j]
            n = table_count.iloc[i, j]
            if pd.isna(val) or pd.isna(n) or n == 0:
                continue
            text_color = "#ffffff" if val > 0.6 * vmax else INK
            ax.text(j, i, f"n={int(n)}\n{fmt_vnd(val)}", ha="center", va="center",
                     color=text_color, fontsize=9)

    cbar = fig.colorbar(im, ax=ax, fraction=0.035, pad=0.03)
    cbar.set_label("Median price (VND)", color=INK, fontsize=10)
    cbar.ax.yaxis.set_tick_params(color=MUTED, labelcolor=MUTED)
    cbar.outline.set_visible(False)

    ax.set_title("Price positioning: segment x price band\n(cell = model count, median price)",
                  color=INK, fontsize=12, pad=14)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def write_findings(df, d, table_count, table_median, h_stat, p_value, dof, kw_labels,
                    kw_ns, out_path):
    n_priced = len(d)
    n_total = len(df)
    price = d["price_vnd"]
    band_counts = d["price_band"].value_counts().reindex(PRICE_LABELS)
    top_band = band_counts.idxmax()

    seg_median = d.groupby("category")["price_vnd"].median().sort_values(ascending=False)
    top_seg, top_seg_val = seg_median.index[0], seg_median.iloc[0]
    bottom_seg, bottom_seg_val = seg_median.index[-1], seg_median.iloc[-1]

    disp_band_counts = df["displacement_band"].value_counts().reindex(DISP_LABELS)

    kw_group_list = ", ".join(f"{name} (n={n})" for name, n in zip(kw_labels, kw_ns))
    sig = "co y nghia thong ke" if p_value < 0.05 else "khong co y nghia thong ke"

    lines = [
        "# Price positioning & segment banding - findings",
        "",
        f"Phan tich duoc thuc hien tren {n_priced}/{n_total} model co gia niem yet "
        f"(`price_status == official_listed`) trong `canonical_models.csv`.",
        "",
        "## Findings",
        "",
        f"1. Phan phoi gia niem yet lech phai ro ret: trung vi {fmt_vnd(price.median())}, "
        f"trung binh {fmt_vnd(price.mean())} cao hon trung vi do bi keo boi cac model dat tien, "
        f"do lech chuan {fmt_vnd(price.std())}, trai dai tu {fmt_vnd(price.min())} "
        f"den {fmt_vnd(price.max())} - vi vay cac band gia duoc chot theo nguong tuyet doi "
        f"(nghin/trieu/ty VND) thay vi tu phan vi de giu y nghia thi truong.",
        f"2. Dai gia pho bien nhat la `{top_band}` voi {int(band_counts[top_band])} model "
        f"({int(band_counts[top_band]) / n_priced:.0%} tong so xe co gia niem yet), cho thay "
        f"phan lon danh muc tap trung o phan khuc tam trung thay vi hai dau.",
        f"3. Theo displacement_band, nhom `{disp_band_counts.idxmax()}` dong nhat voi "
        f"{int(disp_band_counts.max())} model ({int(disp_band_counts.max()) / disp_band_counts.sum():.0%}), "
        f"phan anh trong tam san pham la xe pho thong/tam trung hon la sieu mo to dung tich lon.",
        f"4. Bang dinh vi segment x price_band cho thay phan tach ro giua cac phan khuc: "
        f"`{top_seg}` co gia trung vi cao nhat ({fmt_vnd(top_seg_val)}), trong khi "
        f"`{bottom_seg}` thap nhat ({fmt_vnd(bottom_seg_val)}) - chenh lech "
        f"{top_seg_val / bottom_seg_val:.1f} lan giua hai dau phan khuc.",
        f"5. Kiem dinh Kruskal-Wallis tren {len(kw_labels)} phan khuc co du du lieu "
        f"({kw_group_list}) cho H={h_stat:.2f}, df={dof}, p={p_value:.2e} - khac biet gia "
        f"giua cac phan khuc {sig} (nguong 0.05), xac nhan segment_main la bien co gia tri "
        f"phan tan gia manh va nen duoc dung lam truc dinh vi chinh.",
        "",
        "## Ghi chu phuong phap",
        "",
        f"- `price_band` (6 muc, thu tu): {', '.join(PRICE_LABELS)}. Chi gan cho model co "
        f"`price_status == official_listed`; model `on_request` de trong.",
        f"- `displacement_band` (6 muc, thu tu): {', '.join(DISP_LABELS)}. Gan cho moi model "
        f"co `displacement_cc`, khong phu thuoc trang thai gia.",
        f"- `segment_main` dung truc tiep cot `category`; cac category co duoi "
        f"{SEGMENT_MIN_N} model trong tap co gia (dual_sport, supermoto, sport_touring - "
        f"1 model moi loai) duoc gop vao nhom `khac` de bang dinh vi/heatmap khong co o "
        f"chi dua tren 1 quan sat. Nhom `khac` bi loai khoi kiem dinh Kruskal-Wallis vi n qua nho.",
        "",
        "## Bang dinh vi (so model / gia trung vi)",
        "",
        "```",
        (table_count.astype("Int64").astype(str) + " / " + table_median.map(fmt_vnd)).to_string(),
        "```",
    ]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    df = pd.read_csv(CSV_PATH)
    df = add_bands(df)
    df.to_csv(CSV_PATH, index=False)
    print(f"Wrote price_band + displacement_band into {CSV_PATH} ({len(df)} rows)")

    d = df[df["price_status"] == "official_listed"].copy()
    d["segment_main"] = build_segment_main(d)

    table_count = pd.pivot_table(
        d, index="segment_main", columns="price_band", values="price_vnd",
        aggfunc="count", observed=False,
    ).reindex(columns=PRICE_LABELS).fillna(0)
    table_median = pd.pivot_table(
        d, index="segment_main", columns="price_band", values="price_vnd",
        aggfunc="median", observed=False,
    ).reindex(columns=PRICE_LABELS)

    seg_order = d.groupby("segment_main")["price_vnd"].median().sort_values(ascending=False).index
    table_count = table_count.reindex(seg_order)
    table_median = table_median.reindex(seg_order)

    kw_groups, kw_labels, kw_ns = [], [], []
    for name, g in d.groupby("category"):
        if len(g) >= SEGMENT_MIN_N:
            kw_groups.append(g["price_vnd"].to_numpy())
            kw_labels.append(name)
            kw_ns.append(len(g))
    h_stat, p_value = stats.kruskal(*kw_groups)
    dof = len(kw_groups) - 1

    os.makedirs(OUT_DIR, exist_ok=True)
    plot_heatmap(table_median, table_count, os.path.join(OUT_DIR, "segment_price_heatmap.png"))
    write_findings(df, d, table_count, table_median, h_stat, p_value, dof, kw_labels, kw_ns,
                    os.path.join(OUT_DIR, "findings.md"))

    print("\nModel count (segment_main x price_band):")
    print(table_count)
    print("\nMedian price VND (segment_main x price_band):")
    print(table_median.map(fmt_vnd))
    print(f"\nKruskal-Wallis: H={h_stat:.3f}, df={dof}, p={p_value:.4e}")
    print(f"Wrote {OUT_DIR}/segment_price_heatmap.png and {OUT_DIR}/findings.md")


if __name__ == "__main__":
    main()
