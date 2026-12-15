"""Build the crawl-only canonical dataset (Roadmap task 3; replaces reconcile.py).

Reads only data/master_models.csv (output of allbrands.py) and writes data/canonical_master.csv.
No local-PDF data, no price estimates. Every spec/price value carries <field>_source (page type)
and <field>_url (the page it came from).

Usage: python build_canonical.py [master_csv] [out_csv]
"""
import glob
import os
import sys
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from utils.canonical import (
    classify_price_tristate, extract_year, flag_price, flag_range, flag_torque, model_key,
)

MASTER_CSV = "data/master_models.csv"
HISTORY_GLOB = "data/raw/*.csv"          # per-brand crawl history written by allbrands.py
RAW_FILLS_CSV = "reports/raw_fills_20261006.csv"   # manual raw clean-up log (pre task 0)

# History values written by scraper code that task 2 removed (hardcoded patches, cylinder
# inference from the name, third-party/cross-model values) are never used as backfill donors.
TASK2_FIX_DATE = "2026-10-10"
UNTRUSTED_BEFORE_FIX = {
    ("aprilia", "cylinders"), ("aprilia", "torque_nm"),
    ("moto_guzzi", "cylinders"), ("moto_guzzi", "torque_nm"),
    ("ducati", "cylinders"), ("ducati", "weight_kg"), ("ducati", "seat_height_mm"),
    ("ducati", "tank_liter"),
    ("royal_enfield", "price_vnd"),
    ("voge", "seat_height_mm"),
    ("benda", "torque_nm"), ("benda", "seat_height_mm"),
    ("kawasaki", "tank_liter"),   # W175 static tank was unlabelled before the fix
}
OUT_PATH = "data/canonical_master.csv"
IMAGES_CSV = "data/images.csv"     # written by crawl_images.py (one official image per model)
IMAGE_OK = {"ok", "hotlink_blocked"}   # hotlink_blocked: real image, the platform must store a copy

ALLOWED_SOURCES = {"oem_vn", "dealer_vn", "oem_web_pdf", "oem_foreign", "static_fallback"}
VALUE_FIELDS = [
    "price_vnd", "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "seat_height_mm", "tank_liter",
]
BIG_DISPLACEMENT_CC = 200

# Page type of each record's own page (source_url) — used for fields the scraper did not label.
# (host, path prefix) -> page type; the longest matching prefix wins.
HOST_PAGE_TYPES = {
    ("www.honda.com.vn", ""): "oem_vn",
    ("www.kawasaki-motors.vn", ""): "oem_vn",
    ("www.bmw-motorcycles.vn", ""): "oem_vn",
    ("www.triumph-motorcycles.com.vn", ""): "oem_vn",
    ("www.revzoneyamaha-motor.com.vn", ""): "oem_vn",      # Yamaha Motor VN big-bike site
    ("ducativietnam.com", ""): "oem_vn",                     # Ducati Vietnam official site (until 2026-10)
    ("ducatiasiapacific.com", "/vietnam/"): "oem_vn",        # Ducati Vietnam since 2026-10 (redirect)
    ("www.royalenfield.com", "/vn/"): "oem_vn",
    ("www.harley-davidson.com", "/vn/"): "oem_vn",
    ("harleyvietnam.vn", ""): "dealer_vn",
    ("www.mforcevn.com", ""): "dealer_vn",                   # MForce: Benda/Brixton/CFMOTO/QJ/Voge
    ("motoplexsaigon.com", ""): "dealer_vn",                 # Motoplex: Aprilia/Moto Guzzi
    ("maxmoto.vn", ""): "dealer_vn",
    ("www.facebook.com", "/ducativietnamofficial"): "oem_vn",   # Ducati VN official page (project data rules)
}

# segment_detail = scraper category, except rows the scraper could only call "other", and rows
# whose crawled category is a brand marketing label rather than the cross-brand segment.
SEGMENT_OVERRIDES = {
    ("honda", "GB350S"): "classic",
    ("bmw", "F 450 GS"): "adventure",
    ("bmw", "R 12 G/S"): "adventure",
    ("bmw", "R 12 S"): "retro",
    # Harley VN lists the Sportster family under "Sport"; they are cruisers. harley_scraper.py
    # now maps them to cruiser for new crawls — these entries fix rows already in the history.
    ("harley_davidson", "Nightster"): "cruiser",
    ("harley_davidson", "Nightster Special"): "cruiser",
    ("harley_davidson", "Sportster S"): "cruiser",
    # Cross-brand style taxonomy (design decision 2026-10-12). Distributors label body style
    # inconsistently (BMW R 18 B is a "cruiser" while the Harley Street Glide is "touring"), so
    # these rows follow written definitions, the brand's own family name where it is clear:
    #   sport_touring  road-only (17" wheels front and rear), upright, fairing, luggage-ready
    #   bagger         fixed fairing + hard saddlebags, or the brand's touring family
    #   touring        full dresser: bagger + top case (long-distance two-up)
    #   adventure      19"/21" front wheel, built for unpaved roads
    #   supermoto / dual_sport / bobber / power_cruiser: sub-styles of naked / adventure / cruiser
    ("yamaha", "TRACER 9"): "sport_touring",          # Yamaha: "Sport Touring"
    ("yamaha", "TRACER 9 GT"): "sport_touring",
    ("yamaha", "Tracer 9"): "sport_touring",
    ("yamaha", "Tracer 9 GT"): "sport_touring",
    ("bmw", "F 900 XR"): "sport_touring",
    ("kawasaki", "VERSYS 650"): "sport_touring",       # 17"/17" road wheels
    ("triumph", "TIGER SPORT 660"): "sport_touring",   # 17"/17" road wheels, unlike the Tiger 900
    ("triumph", "TIGER SPORT 800"): "sport_touring",
    ("ducati", "Multistrada V4 RS"): "sport_touring",  # 17" front, unlike the 19" Multistrada V4 S
    ("triumph", "TIGER 850 SPORT"): "adventure",        # Tiger 900 family, 19" front
    ("harley_davidson", "Street Glide"): "bagger",      # Harley: Grand American Touring
    ("harley_davidson", "Road Glide"): "bagger",
    ("harley_davidson", "CVO Street Glide"): "bagger",
    ("harley_davidson", "CVO Road Glide"): "bagger",
    ("harley_davidson", "CVO Road Glide ST"): "bagger",
    ("harley_davidson", "Road King Special"): "bagger",
    ("harley_davidson", "Low Rider ST"): "bagger",      # frame-mounted fairing + hard bags
    ("bmw", "R 18 B"): "bagger",
    ("harley_davidson", "Street Glide Ultra"): "touring",
    ("bmw", "R 18 Transcontinental"): "touring",
    ("ducati", "Diavel V4"): "power_cruiser",
    ("triumph", "ROCKET 3 R"): "power_cruiser",
    ("triumph", "ROCKET 3 GT"): "power_cruiser",
    ("harley_davidson", "Street Bob"): "bobber",
    ("moto_guzzi", "Moto Guzzi V9 Bobber"): "bobber",
    ("triumph", "BONNEVILLE BOBBER"): "bobber",
    ("ducati", "Hypermotard 698 Mono"): "supermoto",
    ("ducati", "Hypermotard 950"): "supermoto",
    ("ducati", "Hypermotard 950 RVE"): "supermoto",
    ("ducati", "Hypermotard 950 SP"): "supermoto",
    ("ducati", "Hypermotard 698 Mono Nera"): "supermoto",
    ("ducati", "Hypermotard V2"): "supermoto",
    ("ducati", "Hypermotard V2 SP"): "supermoto",
    ("ducati", "Multistrada V4 Pikes Peak"): "sport_touring",  # 17" front, as the V4 RS
    ("ducati", "Diavel V4 RS"): "power_cruiser",
    ("kawasaki", "KLX230SM"): "supermoto",
    ("kawasaki", "KLX230R"): "dual_sport",
    ("kawasaki", "KLX230S"): "dual_sport",
    ("yamaha", "XSR700"): "retro",                     # Yamaha: "Sport Heritage", not scramblers
    ("yamaha", "XSR900"): "retro",
    # Model audit (2026-10-13): labels the distributor pages got wrong
    ("honda", "CB350 H'ness"): "classic",              # same platform as the GB350S (Japan: GB350)
    ("benda", "Benda Napoleon 250"): "bobber",         # Benda "NapoleonBob": bobber-style cruiser
    ("benda", "Benda Napoleon 500"): "bobber",
    ("yamaha", "WR155R"): "dual_sport",                # road-legal enduro, not an adventure tourer
}
# Spec values a since-fixed parser bug mis-read from the brand's own page; each entry is the
# value printed on that page (source and URL unchanged). Rows already in the crawl history keep
# the bad value until a re-crawl, so these fix them here.
SPEC_CORRECTIONS = {
    # bmw_scraper animated facts stored "77 | kW (105 hp)" as 77 hp (fixed 2026-10-12;
    # page copy: logs/bmw_f-900-xr_raw.html)
    ("bmw", "F 900 XR", "horsepower_hp"): 105,
    # aprilia/motoguzzi scrapers (Motoplex) took the rounded product-box size ("1100cc") over
    # the detailed spec list (fixed 2026-10-12; values re-read from each detail page)
    ("aprilia", "Aprilia RS660", "displacement_cc"): 659,
    ("aprilia", "Aprilia RSV4 Base", "displacement_cc"): 1099,
    ("aprilia", "Aprilia RSV4 Factory", "displacement_cc"): 1099,
    ("aprilia", "Aprilia RX 125", "displacement_cc"): 124.2,
    ("aprilia", "Aprilia SX 125", "displacement_cc"): 124.2,
    ("aprilia", "Aprilia Tuareg 660", "displacement_cc"): 659,
    ("aprilia", "Aprilia Tuono 660", "displacement_cc"): 659,
    ("aprilia", "Aprilia Tuono V4", "displacement_cc"): 1077,
    ("aprilia", "Aprilia Tuono V4 Factory", "displacement_cc"): 1077,
    ("moto_guzzi", "Moto Guzzi V100", "displacement_cc"): 1042,
    ("moto_guzzi", "Moto Guzzi V7 Special", "displacement_cc"): 853,
    ("moto_guzzi", "Moto Guzzi V7 Stone", "displacement_cc"): 853,
    ("moto_guzzi", "Moto Guzzi V85 TT", "displacement_cc"): 853,
    ("moto_guzzi", "Moto Guzzi V9 Bobber", "displacement_cc"): 853,
    # Triumph VN's Bonneville T120 pages contradict themselves (checked 2026-11-02): the spec
    # table says 85 PS and 82 Nm, while the same table gives 58.8 kW and the highlights above it
    # say 80 PS and 105 Nm. The scraper reads the table. Power is the table's own kW figure
    # (58.8 x 1.341), torque the page's highlight figure; my register agrees with both.
    # T120 and T120 Black differ only in colour and stay two models (design decision 2026-11-02).
    ("triumph", "Bonneville T120", "horsepower_hp"): 78.9,
    ("triumph", "Bonneville T120", "torque_nm"): 105,
    ("triumph", "Bonneville T120 Black", "horsepower_hp"): 78.9,
    ("triumph", "Bonneville T120 Black", "torque_nm"): 105,
}
# Ducati Vietnam's model menu ("XE ĐẠP", the 2026 range), read on 2026-11-22: 12 models on 8
# pages (the Scrambler page holds the four Scrambler models). The other 21 model pages stay
# published (three answer HTTP 500) but the menu no longer offers them; design decision 2026-11-22:
# a Ducati model missing from this menu is discontinued. Prices and specs are not changed.
DUCATI_MENU = {
    "diavel-v4", "panigale-v2s", "panigale-v4", "panigale-v4-s", "multistrada-v2-s",
    "multistrada-v4-s", "streetfighter-v2-s", "streetfighter-v4s", "scrambler",
}

SEGMENT_MAIN = {
    "naked": "naked", "supermoto": "naked",   # road supermotos, as the platform's segment
    "sport": "sport", "sport_touring": "sport",
    "adventure": "adventure_offroad", "dual_sport": "adventure_offroad",
    "cruiser": "cruiser_touring", "bobber": "cruiser_touring", "power_cruiser": "cruiser_touring",
    "touring": "cruiser_touring", "bagger": "cruiser_touring",
    "classic": "retro_classic", "retro": "retro_classic", "scrambler": "retro_classic",
}

CANONICAL_COLS = (
    ["brand", "model_name", "model_name_raw", "model_year", "model_key", "model_family_key",
     "segment_detail", "segment_main", "is_big_displacement", "model_status"]
    + [c for f in VALUE_FIELDS[1:] for c in (
        [f, f"{f}_source", f"{f}_url"] + (["weight_type"] if f == "weight_kg" else []))]
    + ["price_vnd", "price_vnd_source", "price_vnd_url", "price_status", "price_is_odd",
       "has_foreign_spec", "backfilled_fields", "source_url", "scraped_at",
       "flag_price", "flag_torque", "flag_range", "needs_review", "review_reasons",
       "image_url", "image_source_url"]
)


def page_type(url) -> str | None:
    if not isinstance(url, str) or not url:
        return None
    u = urlparse(url)
    best = None
    for (host, prefix), ptype in HOST_PAGE_TYPES.items():
        if u.netloc == host and u.path.startswith(prefix):
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, ptype)
    return best[1] if best else None


def label_sources(df: pd.DataFrame) -> pd.DataFrame:
    """Fill <field>_source/<field>_url for every non-null value. Scraper labels win; unlabelled
    values came from the record's own page (price may have its own price_source_url)."""
    for f in VALUE_FIELDS:
        src_col, url_col = f"{f}_source", f"{f}_url"
        for col in (src_col, url_col):
            if col not in df:
                df[col] = np.nan
        own_url = df["source_url"]
        if f == "price_vnd" and "price_source_url" in df:
            own_url = df["price_source_url"].fillna(df["source_url"])
        unlabelled = df[f].notna() & df[src_col].isna()
        df.loc[unlabelled, url_col] = own_url[unlabelled]
        df.loc[unlabelled, src_col] = own_url[unlabelled].map(page_type)
        # a field with no value carries no source
        df.loc[df[f].isna(), [src_col, url_col]] = np.nan
    return df


def _usable(row, field) -> bool:
    """Does this row hold a real value for field? A price must be numeric and not marked
    not-listed (harley/cfmoto keep a stale number next to price_status=not_listed)."""
    if field == "price_vnd":
        return (pd.notna(pd.to_numeric(row.get("price_vnd"), errors="coerce"))
                and str(row.get("price_status")).lower() not in {"contact", "not_listed"})
    return pd.notna(pd.to_numeric(row.get(field), errors="coerce"))


def _row_source(row, field):
    """(page type, url) of a field's value in a raw history row."""
    src, url = row.get(f"{field}_source"), row.get(f"{field}_url")
    if isinstance(src, str) and src:
        return src, url
    url = row.get("source_url")
    if field == "price_vnd" and isinstance(row.get("price_source_url"), str):
        url = row.get("price_source_url")
    return page_type(url), url


def backfill_from_history(df: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Fill fields the latest crawl left empty (or 'contact') from the most recent older crawl of
    the same (brand, model_name) that had the value (user rule 2026-10-10: a model with full
    known data beats one with gaps). The value keeps its original page type + URL, and the
    field@date goes into backfilled_fields. weight_type travels with weight_kg."""
    df["backfilled_fields"] = ""
    if history.empty:
        return df
    history = history.assign(_t=pd.to_datetime(history["scraped_at"], errors="coerce"))
    groups = {k: g.sort_values("_t", ascending=False) for k, g in history.groupby(["brand", "model_name"])}
    for i, row in df.iterrows():
        older = groups.get((row["brand"], row["model_name"]))
        if older is None:
            continue
        older = older[older["_t"] < pd.to_datetime(row["scraped_at"], errors="coerce")]
        filled = []
        for f in VALUE_FIELDS:
            if _usable(row, f):
                continue
            donors = [r for _, r in older.iterrows() if _usable(r, f)]
            if not donors:
                continue
            d = donors[0]
            src, url = _row_source(d, f)
            if df[f].dtype != object:
                df[f] = df[f].astype(object)
            df.at[i, f] = float(pd.to_numeric(d[f]))
            df.at[i, f"{f}_source"], df.at[i, f"{f}_url"] = src, url
            if f == "price_vnd":
                df.at[i, "price_status"] = "listed"
            if f == "weight_kg":
                df.at[i, "weight_type"] = d.get("weight_type")
            filled.append(f"{f}@{str(d['scraped_at'])[:10]}")
        df.at[i, "backfilled_fields"] = ";".join(filled)
    return df


def load_history(pattern=HISTORY_GLOB, fills_path=RAW_FILLS_CSV) -> pd.DataFrame:
    frames = [pd.read_csv(p, encoding="utf-8-sig", dtype=str).assign(_file=p.replace(os.sep, "/"))
              for p in sorted(glob.glob(pattern))]
    if not frames:
        return pd.DataFrame()
    hist = pd.concat(frames, ignore_index=True, sort=False)
    day = hist["scraped_at"].astype(str).str[:10]

    for brand, field in UNTRUSTED_BEFORE_FIX:
        if field in hist:
            hist.loc[(hist["brand"] == brand) & (day < TASK2_FIX_DATE), field] = np.nan

    # Manual clean-up cells that were only copies of an earlier crawl are dropped, so backfill
    # reaches the original crawl row (its own date + URL). Fills with their own source (Ducati VN
    # Facebook prices, URL in price_source_url) stay.
    try:
        fills = pd.read_csv(fills_path, encoding="utf-8-sig", dtype=str)
    except FileNotFoundError:
        fills = pd.DataFrame()
    for _, f in fills[fills.get("donor_scraped_at", pd.Series(dtype=str)).notna()].iterrows():
        mask = ((hist["_file"] == f["file"]) & (hist["model_name"] == f["model_name"])
                & (day == str(f["row_scraped_at"])[:10]))
        if f["field"] in hist:
            hist.loc[mask, f["field"]] = np.nan
    return hist


def build(master: pd.DataFrame, history: pd.DataFrame | None = None) -> pd.DataFrame:
    df = master.copy()
    for col in [c for f in VALUE_FIELDS for c in (f"{f}_source", f"{f}_url")] + ["weight_type", "price_status"]:
        if col not in df:
            df[col] = np.nan
        df[col] = df[col].astype(object)
    df = backfill_from_history(df, history if history is not None else pd.DataFrame())
    for (brand, name, field), value in SPEC_CORRECTIONS.items():
        df.loc[(df["brand"] == brand) & (df["model_name"] == name), field] = value

    # --- names / year / key
    df["model_name_raw"] = df["model_name"]
    yr = df["model_name"].apply(extract_year)
    df["model_name"] = [n for _, n in yr]
    name_year = pd.Series([y for y, _ in yr], index=df.index, dtype="float")
    # A year in the model name defines the model year; a stored model_year only fills the rest.
    df["model_year"] = name_year.fillna(pd.to_numeric(df.get("model_year"), errors="coerce"))
    # A name without a year whose "<name> 2026" exists in the same brand is the old generation
    # -> 2023 (user rule). Names without a year and without a 2026 twin stay null.
    df["model_family_key"] = df["model_name"].apply(model_key)
    has_2026 = set(zip(df.loc[name_year == 2026, "brand"], df.loc[name_year == 2026, "model_family_key"]))
    old_gen = name_year.isna() & df["model_year"].isna() & pd.Series(
        [(b, k) in has_2026 for b, k in zip(df["brand"], df["model_family_key"])], index=df.index)
    df.loc[old_gen, "model_year"] = 2023
    df["model_year"] = df["model_year"].astype("Int64")
    # model_key identifies one row: family key + model year, so generations don't collide
    df["model_key"] = [k if pd.isna(y) else f"{k}_{y}" for k, y in zip(df["model_family_key"], df["model_year"])]

    # --- price: 3-state, null when not an official listed price
    price_status_raw = df["price_status"] if "price_status" in df else pd.Series(None, index=df.index)
    tri = [classify_price_tristate(p, s) for p, s in zip(df["price_vnd"], price_status_raw)]
    df["price_vnd"] = [p for p, _ in tri]
    df["price_status"] = [s for _, s in tri]

    # --- numeric specs (report anything non-numeric instead of silently dropping it)
    for f in VALUE_FIELDS[1:]:
        num = pd.to_numeric(df[f], errors="coerce")
        bad = df[f].notna() & num.isna()
        if bad.any():
            print(f"  ! {f}: {bad.sum()} non-numeric value(s) nulled: "
                  f"{df.loc[bad, ['brand', 'model_name_raw', f]].values.tolist()}")
        df[f] = num

    df = label_sources(df)

    # --- weight: one universal weight field; plain weights are 'unspecified'
    df.loc[df["weight_kg"].notna() & df["weight_type"].isna(), "weight_type"] = "unspecified"
    df.loc[df["weight_kg"].isna(), "weight_type"] = np.nan

    # --- segments
    cat = df["category"].astype("string").str.strip().str.lower()
    override = pd.Series([SEGMENT_OVERRIDES.get((b, n)) for b, n in zip(df["brand"], df["model_name"])],
                         index=df.index)
    df["segment_detail"] = override.fillna(cat)
    df.loc[~df["segment_detail"].isin(SEGMENT_MAIN), "segment_detail"] = np.nan
    df["segment_main"] = df["segment_detail"].map(SEGMENT_MAIN)

    df["is_big_displacement"] = df["displacement_cc"] >= BIG_DISPLACEMENT_CC
    df["price_is_odd"] = df["price_vnd"].notna() & (df["price_vnd"] % 1000 != 0)
    spec_src_cols = [f"{f}_source" for f in VALUE_FIELDS[1:]]
    df["has_foreign_spec"] = df[spec_src_cols].isin({"oem_foreign", "static_fallback"}).any(axis=1)

    # discontinued = taken down from the brand's listing: absent from the brand's latest crawl
    # (row kept from an older snapshot). Still listed = continued.
    scraped = pd.to_datetime(df["scraped_at"], errors="coerce").dt.normalize()
    carry_over = scraped < scraped.groupby(df["brand"]).transform("max")
    df["model_status"] = np.where(carry_over, "discontinued", "continued")
    # Ducati VN offers fewer models than it has pages: a page can stay published after the model
    # leaves the range. A Ducati page missing from the site's model menu is discontinued.
    slug = df["source_url"].astype(str).str.extract(r"ducatiasiapacific\.com/vietnam/model/([^/?#]+)")[0]
    off_menu = df["brand"].eq("ducati") & slug.notna() & ~slug.isin(DUCATI_MENU)
    df.loc[off_menu, "model_status"] = "discontinued"

    # --- QA flags + needs_review (auto-flag for a human; never excludes the row)
    df["flag_price"] = flag_price(df["price_vnd"])
    df["flag_torque"] = flag_torque(df["torque_nm"], df["displacement_cc"])
    df["flag_range"] = flag_range(df["seat_height_mm"], df["weight_kg"])
    reasons = {
        "flag_price": df["flag_price"],
        "flag_torque": df["flag_torque"],
        "flag_range": df["flag_range"],
        "price_undetermined": df["price_status"] == "undetermined",
        "weight_type_unknown": df["weight_type"] == "unknown",
        "no_segment": df["segment_detail"].isna(),
    }
    reason_df = pd.DataFrame(reasons).fillna(False).astype(bool)
    df["review_reasons"] = reason_df.apply(lambda r: ";".join(k for k, v in r.items() if v), axis=1)
    df["needs_review"] = reason_df.any(axis=1)

    return df.reindex(columns=CANONICAL_COLS)


def attach_images(out: pd.DataFrame, path=IMAGES_CSV) -> pd.DataFrame:
    """image_url / image_source_url from crawl_images.py. Only an image read from the row's own
    page (image_source_url == source_url) and judged usable is kept; anything else stays null."""
    out = out.copy()
    out["image_url"], out["image_source_url"] = pd.NA, pd.NA
    if not os.path.exists(path):
        print(f"  images: {path} not found, image columns left empty (run crawl_images.py)")
        return out
    img = pd.read_csv(path, encoding="utf-8-sig")
    img = img[img["image_status"].isin(IMAGE_OK)].drop_duplicates(["brand", "model_key"])
    m = out[["brand", "model_key", "source_url"]].merge(
        img[["brand", "model_key", "image_url", "image_source_url"]], on=["brand", "model_key"], how="left")
    same_page = m["image_source_url"].eq(m["source_url"])
    out["image_url"] = m["image_url"].where(same_page).values
    out["image_source_url"] = m["image_source_url"].where(same_page).values
    return out


def check(out: pd.DataFrame) -> list[str]:
    """Integrity checks that must hold before writing (task 5 turns these into validate.py)."""
    errors = []
    for f in VALUE_FIELDS:
        src = out[f"{f}_source"]
        bad = out[f].notna() & ~src.isin(ALLOWED_SOURCES)
        if bad.any():
            errors.append(f"{f}: {bad.sum()} value(s) with source outside {sorted(ALLOWED_SOURCES)}: "
                          f"{out.loc[bad, ['brand', 'model_name', f'{f}_source', f'{f}_url']].values.tolist()}")
        no_url = out[f].notna() & out[f"{f}_url"].isna()
        if no_url.any():
            errors.append(f"{f}: {no_url.sum()} value(s) without {f}_url")
    if out["weight_kg"].notna().sum() != out["weight_type"].notna().sum():
        errors.append("weight_kg / weight_type not paired")
    no_page = out["image_url"].notna() & out["image_source_url"].isna()
    if no_page.any():
        errors.append(f"image_url: {no_page.sum()} image(s) without image_source_url")
    off_site = out["image_source_url"].notna() & ~out["image_source_url"].map(page_type).isin({"oem_vn", "dealer_vn"})
    if off_site.any():
        errors.append(f"image_source_url: {off_site.sum()} page(s) outside the official VN sites")
    dup = out.duplicated(["brand", "model_key"], keep=False)
    if dup.any():
        errors.append(f"duplicate (brand, model_key): "
                      f"{out.loc[dup, ['brand', 'model_name_raw']].values.tolist()}")
    return errors


def report(out: pd.DataFrame, n_in: int) -> None:
    print(f"\n=== canonical: {len(out)} rows (from {n_in} master rows), {out['brand'].nunique()} brands")
    print(f"  ≥{BIG_DISPLACEMENT_CC}cc: {int(out['is_big_displacement'].sum())} | "
          f"≥{BIG_DISPLACEMENT_CC}cc with torque_nm: "
          f"{int((out['is_big_displacement'] & out['torque_nm'].notna()).sum())}")
    print(f"  price_status: {out['price_status'].value_counts().to_dict()}")
    print(f"  price_is_odd: {int(out['price_is_odd'].sum())} | has_foreign_spec: "
          f"{int(out['has_foreign_spec'].sum())} | model_status: {out['model_status'].value_counts().to_dict()}")
    bf = out["backfilled_fields"].fillna("")
    print(f"  backfilled from history: {int((bf != '').sum())} rows, fields "
          f"{bf[bf != ''].str.split(';').explode().str.split('@').str[0].value_counts().to_dict()}")
    print(f"  segment_main: {out['segment_main'].value_counts(dropna=False).to_dict()}")
    print(f"  weight_type: {out['weight_type'].value_counts(dropna=False).to_dict()}")
    print(f"  needs_review: {int(out['needs_review'].sum())} | with image: "
          f"{int(out['image_url'].notna().sum())}")
    reasons = out["review_reasons"].str.split(";").explode()
    print(f"    reasons: {reasons[reasons != ''].value_counts().to_dict()}")
    for f in VALUE_FIELDS:
        vc = out[f"{f}_source"].value_counts().to_dict()
        print(f"  {f:16s} non-null {out[f].notna().sum():4d} | {vc}")


def main(master_path=MASTER_CSV, out_path=OUT_PATH):
    master = pd.read_csv(master_path, encoding="utf-8-sig")
    out = attach_images(build(master, load_history()))
    errors = check(out)
    if errors:
        print("Canonical NOT written — integrity check failed:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    out.to_csv(out_path, index=False, encoding="utf-8-sig")
    report(out, len(master))
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:3])
