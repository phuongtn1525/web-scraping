# Data lineage — MotoVN canonical dataset

Status as of 2026-10-10 (Roadmap task 6). This document covers where every value in
`data/canonical_master.csv` comes from, why locally downloaded PDF files were cut out of it,
and how much data coverage the cut cost.

## 1. Pipeline

```
brand websites (VN pages first, then labelled fallbacks)
   │  scrapers/<brand>_scraper.py   (registry: scrapers/__init__.py SCRAPERS, 15 brands)
   ▼
data/raw/<brand>.csv          append-only crawl history, one snapshot per crawl date
   │  allbrands.py            latest snapshot per (brand, model)
   ▼
data/master_models.csv
   │  build_canonical.py      source labels, 3-state price, flags, history backfill
   ▼
data/canonical_master.csv     190 models, 15 brands
   │  validate.py             QA gate: must exit 0 before any export
   ▼
reports/qa_report.csv  →  Supabase export (task 7)
```

## 2. Why local PDF files were cut

Before 2026-10-06, the canonical dataset merged two inputs: the web crawl, and spec values
parsed from brochure PDFs that had been downloaded by hand into `data/raw-pdf/`. That merge
(`legacy/reconcile.py`) had three integrity problems:

1. **No traceable source.** A local PDF has no URL that a reader can open to check the value.
   You cannot tell which market, model year or revision the file describes, or whether the
   brand still publishes it.
2. **Rows that exist only in a PDF.** 13 rows came only from a PDF (`match_status = pdf_only`).
   - 9 of them were models that are not on any Vietnamese listing, e.g. the Ducati Monster, the
     SuperSport 950 and the Yamaha R9 European brochure. They do not describe the VN market.
   - The other 4 were duplicates of models already crawled (Yamaha MT-09, MT-09 SP, TRACER 9,
     TRACER 9 GT).
3. **Estimated prices.** The archive held 28 price estimates (`price_vnd_estimate`,
   regression/analogy based). An estimate is not an observed price and must not be mixed with
   listed prices.

The rule is now **null over fabrication**: a value is either crawled from a page with a URL, or
it is left empty. The pre-cut state is frozen in `data/archive/*_pre_pdfcut_20261006.csv` and in
git tag `pre-pdf-cut`.

## 3. Allowed sources

Every value in a `<field>` column has a `<field>_source` page type and a `<field>_url`.

| Priority | `<field>_source` | Meaning | Example |
|---|---|---|---|
| 1 | `oem_vn` | Brand's official Vietnamese site or official VN social page | honda.com.vn, kawasaki-motors.vn, Ducati Vietnam official Facebook (prices) |
| 1 | `dealer_vn` | Official VN distributor / dealer site | harleyvietnam.vn, motoplexsaigon.com (Aprilia, Moto Guzzi) |
| 2 | `oem_web_pdf` | Spec PDF **published on the brand's website** and fetched during the crawl | Royal Enfield (its site publishes specs only as PDF) |
| 3 | `oem_foreign` | Brand's own foreign official page, used only when the VN page lacks the field | kawasaki.com (US), vogeglobal.com, royalenfield.com (other markets) |
| 3 | `static_fallback` | The single allowed hardcoded value: Kawasaki W175 tank 12.1 L (from the US page) | not used in the current build: the value is now crawled live from the US page as `oem_foreign` |

Not allowed: locally downloaded PDFs, estimates/imputation, third-party spec sites (e.g.
1000ps.com) and private importers. Kove was dropped because its only VN source was a private
importer.

`validate.py` enforces these rules. It fails on:
- a source outside the table above;
- a fallback value without a URL;
- an estimate column;
- weight without a weight type;
- a ≥200cc row without displacement;
- a duplicate `(brand, model_key)`;
- an invalid `model_status`.

### Other lineage columns

- `source_url`, `scraped_at`: the page and date of the model's latest crawl.
- `backfilled_fields`: `field@date` for values filled from an **older crawl of the same model**
  because the latest crawl left them empty or showed "liên hệ". Such a value keeps the page type
  and URL of the crawl it came from. Six rows use this. Four are Ducati prices from Ducati Vietnam
  Facebook posts. The other two are BMW R 1300 GS tank and CFMOTO 450SR seat height, both from the
  2026-09-08 crawl.
- `model_status`: `continued` if the model is on the brand's current listing. `discontinued`
  if it was crawled before but is gone from the latest listing; the row is kept from its last
  snapshot.
- `has_foreign_spec`: at least one spec field comes from `oem_foreign`, `oem_web_pdf` or
  `static_fallback`.

## 4. Coverage before and after

Sources: `reports/coverage_before.csv` (archive, 194 rows), `reports/coverage_after.csv`
(crawl-only, 190 rows), and `reports/coverage_diff.csv` (brand × field). All brands combined:

| Field | Non-null before | of which local PDF | Non-null after | VN page | Brand web PDF | Foreign OEM |
|---|---:|---:|---:|---:|---:|---:|
| price_vnd | 166 (85.6%) | 0 | 180 (94.7%) | 180 | 0 | 0 |
| displacement_cc | 194 (100%) | 13 | 190 (100%) | 186 | 2 | 2 |
| cylinders | 193 (99.5%) | 13 | 188 (98.9%) | 184 | 2 | 2 |
| horsepower_hp | 194 (100%) | 13 | 190 (100%) | 186 | 2 | 2 |
| torque_nm | 194 (100%) | 13 | 190 (100%) | 185 | 2 | 3 |
| weight_kg | 192 (99.0%) | 13 | 190 (100%) | 186 | 2 | 2 |
| weight_type | 63 (32.5%) | 13 | 190 (100%) | 186 | 2 | 2 |
| seat_height_mm | 193 (99.5%) | 13 | 190 (100%) | 183 | 2 | 5 |
| tank_liter | 193 (99.5%) | 13 | 190 (100%) | 185 | 2 | 3 |

In the "before" columns, "crawl" also included foreign-market pages reached by crawl. The archive
did not label them separately (3 rows had `spec_is_foreign = True`).

What changed:

- **Local PDF values: 13 → 0** for every spec field. **Price estimates: 28 → 0.**
- **Price coverage went up** (85.6% → 94.7%), because:
  - Ducati prices come from the official VN Facebook posts (26.9% → 57.9% of Ducati rows).
  - BMW, Royal Enfield and Yamaha prices are now 100%.
  - All 190 rows have a price status: 180 `official_listed` and 10 `on_request` (8 Ducati,
    2 Harley-Davidson). `on_request` is the brand's official status, not missing data.
- **weight_type 32.5% → 100%**: a plain weight on the source page is now labelled
  `unspecified` instead of being left empty.
- **One loss: cylinders, Aprilia RX 125 / SX 125.** The old value was inferred from the model
  name, not read from a page, so it is now null. Both are under 200cc and outside the analysis
  scope.
- Fallback sources are rare and labelled:
  - `oem_foreign`, all spec fields: Royal Enfield Classic 350 and New Himalayan 450.
  - `oem_foreign`, single fields: Benda Napoleon 250 torque, Benda Chinchilla 500 and
    Napoleon 500 seat height, Voge DS900X seat height, Kawasaki W175 tank.
  - `oem_web_pdf`: Royal Enfield Guerrilla 450 and Super Meteor 650.

### Row count: 194 → 190

| Change | Rows | Models |
|---|---:|---|
| Removed: existed only in a local PDF | −9 | Ducati Monster, Monster+, Multistrada V2, Panigale V2, Panigale V2 Bayliss 20th Anniversary, SuperSport 950, SuperSport 950 S; Yamaha R9 (EU brochure); Royal Enfield Himalayan 450 |
| Removed: PDF rows duplicating a crawled model | −4 | Yamaha MT-09, MT-09 SP, TRACER 9, TRACER 9 GT |
| Added: new on the VN listings since the archive | +9 | Honda CB500 Hornet 2026, CB650R 2026, CBR500R 2026, CBR650R 2026, NX500 2026, GB350S; BMW F 450 GS, R 12 G/S, R 12 S |
| Renamed (same page `panigale-v2-new`) | 0 | Ducati Panigale New V2 → Panigale V2 S |

Net: 194 − 9 − 4 + 9 = 190 (the rename is one row before and one row after).

## 5. Analysis sample (≥200cc)

Price analysis (price–torque correlation, K-Means) uses `is_big_displacement`
(`displacement_cc ≥ 200`).

| | Before | After |
|---|---:|---:|
| Rows ≥200cc | 184 | 180 |
| … with `torque_nm` | 184 | **180** |
| … torque from a VN page | 168 | 175 |
| … torque from a brand web PDF | — | 2 |
| … torque from a foreign OEM page | 3 (unlabelled) | 3 |
| … torque from a local PDF | 13 | 0 |

The crawl-only dataset therefore keeps **n = 180** bikes ≥200cc with torque, all traceable to a
URL. More of them come from VN pages than before (168 → 175).

## 6. Why the price time series covers only June–July 2026

**Reason: the market was mostly frozen, so the crawl frequency was deliberately reduced.** The
crawl started near-daily in June. During June–July, observation showed that VN list prices
almost never move. The VN market changes through the model line-up rather than through price:
- New model years replace old ones on the brand listings.
- Old models disappear from the listing. Only some brands keep old stock listed, at an unchanged
  price.

After July, crawling more often added almost no new information. Crawls were therefore spaced
further and further apart, aimed at catching line-up changes rather than price moves.

The crawl history in `data/raw/*.csv` spans 26 crawl dates, from 2026-06-11 to 2026-10-10:

| Month | Crawl dates |
|---|---|
| June | 11, 21, 22, 23, 24, 25, 27, 30 |
| July | 2, 10, 12, 14, 15, 18, 19, 20, 21, 23, 29 |
| August | 23, 28 |
| September | 4, 8, 9 |
| October | 6, 10 |

The data supports this decision:

- **Prices stayed put.** The 24 dates in `price_history.csv` run from 11 June to 9 September.
  That file is built by `build_price_history.py`, which skips Moto Guzzi and Royal Enfield.
  - Only 2 of 183 models changed price: Kawasaki Meguro S1 and W230 each rose by 2,000,000 VND
    on 10 July.
  - Every other model kept the same listed price for the whole period.
  - The October crawls show the same pattern: price moves come with a new model year.
    - The full crawl history (`export/supabase/price_snapshots.csv`, 26 dates) adds 4 changes,
      all in October.
    - Three are a new model-year page taking over the same model name, not a price change on
      the same bike:
      - BMW R 1300 GS → `r1300gs-2026.html`, 789 → 849 million VND.
      - Kawasaki Eliminator 500 2025 → 2027, 182.8 → 184.3 million VND.
      - Kawasaki Vulcan S ABS 2023 → 2027, 251 → 254.5 million VND.
    - Only Yamaha MT-03 changed price on the same page: 129 → 132 million VND, seen 6 October.
- **The line-up changed instead.** 16 models dropped off the brand listings and are kept as
  `model_status = discontinued`:
  - Yamaha MT-07, MT-09 and MT-09 SP were replaced by their 2026 pages.
  - Honda CB650R/CBR650R 2024 and CB350 H'ness were removed.
  - Kawasaki KLE500 and Vulcan S were replaced by 2027 KLE500 SE / Vulcan S ABS, and the KLX230
    range was removed.
  - BMW R 18 Transcontinental, S 1000 R 2022, F 900 XR and R nineT Scrambler were removed.

  New models appeared: Honda's 2026 models and GB350S, and BMW F 450 GS, R 12 G/S and R 12 S.
- **Only June–July is dense enough for a series.** Between 21 June and 29 July the crawl ran
  18 times in 39 days. After 29 July there are 7 dates, with gaps of up to 25 days
  (29 July → 23 August) and 27 days (9 September → 6 October).
- **The October crawls use the fixed scrapers.**
  - The 2026-10-10 crawl uses the scrapers fixed in Roadmap task 2.
  - Earlier values of the fields those fixes changed are not reused (`UNTRUSTED_BEFORE_FIX` in
    `build_canonical.py`); Royal Enfield price is one example.

The canonical dataset is therefore a **cross-section**: each model's latest crawled state, with
`model_status` recording which models left the listings. Time-series price analysis is limited
to the June–July window, and its main finding is price stability itself.
