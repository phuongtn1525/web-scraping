# MotoVN Scraper Progress

## Done ✅
- honda.csv — 15 big bikes, all columns clean

## In Progress ⚠️
- kawasaki — specs OK, price null (JS-rendered)
  - Cần kiểm tra Ctrl+U xem RRP_Numeric có value không
  - Nếu không → cần Selenium

## Not Started ❌
- yamaha, triumph, ducati, aprilia
- harley, royal_enfield, cfmoto, moto_guzzi

## Key fixes done
- extract_numbers() — handles Vietnamese . and , separators
- honda: category=4 filter, cylinders x[yi]-lanh regex
- kawasaki: price from detail page (div.headThree)

## Schema
brand, model_name, category, price_vnd, availability,
displacement_cc, cylinders, horsepower_hp, torque_nm,
weight_kg, seat_height_mm, tank_liter, source_url, scraped_at

## Pipeline infrastructure (2026-07-23)
- Added `utils/canonical.py` (shared year/model-key/price-classification logic used by both
  `normalize_schema.py` and the new reconciliation pipeline).
- Added `allbrands_pdf.py` — unified multi-brand PDF runner (fixes the old per-brand scripts
  clobbering `data/raw/pdf/master_pdf.csv`).
- Added `reconcile.py` — joins crawl + PDF masters into `data/canonical_master.csv` with
  per-field provenance, 3-state price status (`official_listed`/`on_request`/`undetermined`),
  and displacement-based price estimation for unpriced rows.
## Roadmap — PDF cut-over to crawl-only (2026-10-06)

### Pre-task-0 data clean-up (data/raw only)
- Filled 21 null/contact cells in latest snapshot rows of `data/raw/*.csv`; every change is in
  `reports/raw_fills_20261006.csv`. Originals backed up to `data/raw_backup_20261006/`.
- Added `model_year` column to every raw CSV (year from name; `<name>` without year whose
  `<name> 2026` exists → 2023).
- User rules: Royal Enfield spec PDFs linked from the RE website count as crawl (only local PDF
  files are excluded); Ducati promo price on the official Ducati VN page/FB = official price;
  BMW rows with the same model name share data across URL changes; Ducati "Panigale New V2"
  renamed to "Panigale V2 S" in raw.
- Scrapers don't produce these yet → next `allbrands.py` run will reintroduce the nulls / old
  name until task 2–3 move the rules into code.

### Task 0 — snapshot baseline ✅ (2026-10-06)
- `data/archive/canonical_master_pre_pdfcut_20261006.csv` (194 rows),
  `data/archive/master_models_pre_pdfcut_20261006.csv` (181 rows). git tag `pre-pdf-cut`.
- `master_pdf.csv` deliberately NOT archived: user decision to drop all local-PDF data. (It
  lives at `data/raw-pdf/pdf/master_pdf.csv`, not `data/raw/pdf/` as the code expects.)
- `scripts/source_coverage.py` → `reports/coverage_before.csv` (brand × field).
- Baseline: 194 rows, 184 ≥200cc; torque_nm non-null 184, from crawl 171, crawl + VN-market 168.
  13 rows fully from PDF (ducati 7, yamaha 5, royal_enfield 1); 28 rows price `estimated`
  (ducati 19, yamaha 5, harley 2, bmw 1, royal_enfield 1); 3 royal_enfield rows are crawl but
  foreign-market spec (Classic 350 AU, Super Meteor 650 AU, New Himalayan 450 IN).
- Known gaps the coverage file cannot see: kawasaki `FALLBACK_STATIC_SPECS` (W175 tank) is
  labelled `crawl`; canonical has 11 duplicate (brand, model_key).

### Task 1 — crawl gap per brand ✅ (2026-10-06)
- `reports/crawl_gap.csv` (15 rows). Evidence HTML in `logs/<brand>_<model>_raw.html`
  (fetched by `scripts/fetch_samples.py`; not committed).
- Local-PDF rows (13: ducati 7, yamaha 5, RE 1) are all duplicates/old variants of models already
  crawled → just drop, no scraper work.
- Estimated prices (15 on crawl rows) are on_request on the VN page → drop estimates, keep
  on_request. Exception: BMW R 12 nineT shows a pre-order price (689 tr) the scraper misses.
- Scraper gaps for task 2 (`vn_page_has_field = yes`): BMW cylinders written as words
  ("hai xi-lanh", "2 xy-lanh"); BMW weight takes dry instead of wet (F 450 GS, R 12 G/S —
  check all BMW); Kawasaki Z900RS SE weight label "Trọng lượng*"; RE Classic 350 spec-PDF link
  is set by JS; BMW R 12 nineT pre-order price. Unknown: CFMOTO 450SR seat (Wix, JS-rendered).
- Accepted nulls/carry-overs: BMW R 1300 GS 2026 page has no tank row; F 900 XR delisted (404).
- Labelling only: Kawasaki W175 static tank, RE foreign-market specs.

### Task 2 — purge non-crawl values ✅ (2026-10-10)
Code changes (dry-run CSVs in `reports/task2_review/`, via `scripts/dry_run.py`):
- base: `mark_field_source` / `fill_missing` write `<field>_source` + `<field>_url`;
  `warn_same_price` (called in allbrands); `weight_type` added to SCHEMA_FIELDS.
- kawasaki: weight by label type (wet > wet_no_fuel > dry), W175 tank labelled.
- bmw: cylinders "hai xi-lanh"/"xy-lanh", "ccm", wet weight + weight_type, "mã lực" HP,
  pre-order price ("giá nhận đặt sớm từ N triệu").
- royalenfield: Classic 350 specs via IN page fallback (labelled), removed hardcoded Hunter price.
- ducati: variant specs matched by tab label (no index pairing), malformed-row skip, retry,
  removed static patches, "Panigale New V2" → "Panigale V2 S".
- aprilia/motoguzzi: removed static patch + cylinder inference.
- benda: global fallback reads only the model's own JS spec block (fixed cross-model torque/seat).
- harley/benda/voge fallbacks labelled; allbrands keys → motoguzzi / royalenfield history files.
User decisions (2026-10-10):
- weight_type: no per-scraper wet/dry parsing for the other 12; `default_weight_type()` (called in
  allbrands/dry_run) sets `unspecified` wherever weight_kg exists without a type.
- Voge: 1000ps.com dropped; DS900X seat height now from vogeglobal.com/ds900x (`oem_foreign`)
  = 825 mm (1000ps had 850). `foreign_web` removed from SOURCE_TYPES.
- Kawasaki price stays on kawasaki-motors.vn; MaxMoto added as warn-only cross-check (5 models
  matched; ELIMINATOR 500 OEM 184.3 tr vs MaxMoto 182.8 tr — OEM was 182.8 on 10-06).
- Note: OEM Kawasaki listing dropped from 27 to 21 cards on 2026-10-10 (Z H2 SE, Vulcan S, KLE500,
  KLX230 S/SM/R no longer listed).
- Known util bug (not fixed): `extract_numbers("151.000.000")` → 151000 (only one thousands
  separator is removed). Current callers aren't hit (Honda strips dots first).
Full crawl 2026-10-10 (`python allbrands.py`, 15 brands, all OK) → `data/master_models.csv`:
- 190 rows (was 181): honda 15→21, bmw 15→18; others unchanged. 174 rows scraped today, 16 are
  carry-over snapshots of models no longer on the listing pages (yamaha MT-07/MT-09/MT-09 SP,
  honda 3, kawasaki 6, bmw 4).
- Non-null before→after: price 166→176, cylinders 180→188, weight 179→190, seat 180→189,
  tank 180→189; displacement/HP/torque 190/190. ≥200cc rows: 180, all with torque_nm.
- weight_type: unspecified 120, wet 38, dry 6, kerb 5, wet_no_fuel 4, unknown 1 (Ducati
  Streetfighter V2), null 16 = exactly the 16 carry-over rows (scraped before weight_type existed)
  → task 3 must decide: null their weight or label them.
- Labelled non-VN-page fields: oem_foreign (Kawasaki US, RE IN/AU, Voge global, Benda global),
  oem_web_pdf (RE spec PDFs); Harley price_vnd_source = oem_vn (price from VN page, not listing).
- Same-price warnings — confirmed correct by user 2026-10-10 (genuine list prices, not
  misalignment; do not set needs_review for these): yamaha Ténéré 700 /
  Tracer 9 369 tr; kawasaki ZX-6R / Z900 299 tr; harley Road King Special / Street Glide / CVO
  Road Glide 1,339.9 tr; triumph Speed Twin 900 / Tiger Sport 800 399.9 tr.

### Task 3 — build crawl-only canonical ✅ (2026-10-10)
- Weight: weight_kg is treated as one universal "weight" field (brands publish wet/dry/kerb
  differently). Keep weight_kg on all rows; the 16 carry-over rows without a type get
  `weight_type = unspecified`. weight_type stays as an informational column.
- `segment_detail` = scraper `category` (11 values); `other` remapped: Honda GB350S → classic,
  BMW F 450 GS / R 12 G/S → adventure, BMW R 12 S → retro.
- `segment_main` (5): naked ← naked; sport ← sport, sport_touring; adventure_offroad ←
  adventure, dual_sport, supermoto; cruiser_touring ← cruiser, touring; retro_classic ← classic,
  retro, scrambler.
- `needs_review` = any of flag_price / flag_torque / flag_range, price_status `undetermined`,
  weight_type `unknown`, or carry-over row (scraped_at older than the brand's latest crawl).
  NOT set for the user-confirmed same-price groups.
- `is_big_displacement` = displacement_cc ≥ 200.
Result (`python build_canonical.py` → `data/canonical_master.csv`; `reconcile.py` → `legacy/`):
- 190 rows / 15 brands (old reconcile canonical: 194 incl. 13 local-PDF-only rows). No
  price_vnd_estimate / pdf / estimated values. Built-in integrity check passes.
- ≥200cc: 180, all with torque_nm. Price: official_listed 176, on_request 14, undetermined 0.
- Sources (price): oem_vn 152, dealer_vn 24. Specs: mostly oem_vn (~143) / dealer_vn (~42);
  oem_foreign on 7 rows (RE Classic 350 + New Himalayan 450, Kawasaki W175 tank via US page —
  the live crawl succeeded so static_fallback was not needed, Benda ×3, Voge seat); oem_web_pdf 2.
- model_year rule applied (7 rows → 2023); model_key now unique (family key + year).
- segment_main: cruiser_touring 46, naked 42, adventure_offroad 38, retro_classic 33, sport 31.
- needs_review 19: carry_over 16, weight_type_unknown 1 (Ducati Streetfighter V2), flag_price 1
  (Harley Nightster 599,900,900 — user-confirmed real), flag_range 1 (CFMOTO 450SR, seat null).

### Task 4 — consolidate pipeline entry points ✅ (2026-10-10)
- Single registry `scrapers.SCRAPERS` (16 brands incl. cfmoto + kove); `allbrands.py` and
  `scripts/dry_run.py` import it. `ALL_SCRAPERS` derived from it for legacy only.
- Kove (hypmoto.com, private importer → `dealer_vn` in build_canonical HOST_PAGE_TYPES) dry-run:
  1 model (Kove 450 Rally, price contact). → REMOVED same day (user: Kove not officially
  launched in VN; private importer only): scraper, registry entry, BRAND_URLS, host map deleted.
- `main.py` → `legacy/main.py`, `data/processed/` (empty) → `legacy/data/processed/`;
  `merge_all_brands()` default output moved there.
- `requirements.txt` rewritten as UTF-8 (was UTF-16), pinned to `.venv`, + python-dotenv 1.2.2,
  playwright 1.60.0 (greenlet, pyee).
- `logs/*.log` in .gitignore and untracked (files kept on disk).
- build_canonical: a year in the model name now always defines model_year (stored value only
  fills names without a year); no row changed on current data.
- Gotcha documented: `allbrands.py --only/--skip` rewrites master_models.csv with only those brands.

### Task 5 — QA gate ✅ (2026-10-10)
- `validate.py` → `reports/qa_report.csv` (level, check, brand, model_name, model_key, field,
  detail); exit 1 on any error. Standard pipeline: allbrands.py → build_canonical.py → validate.py.
- Current canonical (190 rows): PASS — 0 errors, 13 warnings: same_price_diff_displacement 12
  rows in 5 groups (Harley 1,339.9 tr ×3, Kawasaki 151 tr KLX230S/KLX230SM/Ninja 500, Kawasaki
  299 tr ZX-6R/Z900, Triumph 399.9 tr, Yamaha 369 tr Tracer 9/Ténéré 700 — all user-confirmed)
  and price_is_odd 1 (Harley Nightster 599,900,900, confirmed).
- Negative test: a corrupted copy (pdf source, foreign value without URL, estimate column,
  missing weight_type, wrong is_big_displacement, duplicate key) → all 6 caught, exit 1.
- weight_type has no own source column (scrapers take it from the same weight label); the
  "different source" check runs only if a `weight_type_source` column ever appears.

### Pre-task-6 review (2026-10-10)
- User re-confirmed all same-price warnings: Harley (same price, different types), Kawasaki
  (different classes), Triumph, Yamaha — correct.
- New `model_status` (continued 174 / discontinued 16) replaces `availability`/`is_carry_over`.
  Live check of the 16: Yamaha MT-07/MT-09/MT-09 SP redirect to the 2026 pages; Honda ×3 and BMW
  R 18 Transcontinental / S 1000 R 2022 → 404; Kawasaki KLE500/KLX230 R/S/SM/Vulcan S →
  "Không Tìm Thấy Trang". Kawasaki Z H2 SE, BMW F 900 XR, R nineT Scrambler pages still open
  by direct URL but are off the listing → discontinued (user decision).
- Discontinued no longer sets needs_review → needs_review 19 → 2 (Ducati Streetfighter V2
  weight_type unknown; Harley Nightster odd price).
- History backfill added (see CLAUDE.md): 6 rows — Ducati Diavel V4 939 tr, Hypermotard 950 SP
  619 tr, Multistrada V2 S 559 tr, Panigale V2 S 599 tr (Ducati VN Facebook, URLs kept;
  on_request 14 → 10); BMW R 1300 GS tank 19 L (crawl 2026-09-08, r1300gs.html); CFMOTO 450SR
  seat 785 mm (crawl 2026-09-08). Aprilia RX/SX 125 cylinders stay null (history values were
  inferred from the name — blocked).
- validate.py: + model_status check. PASS, 0 errors, 13 warnings (all confirmed).
- User 2026-10-10: Kawasaki KLE500 → KLE500 SE (2027) and Vulcan S → Vulcan S ABS (2027) are
  the current listing pages (already `continued`); the old pages stay discontinued. Ducati VN
  Facebook "giá ưu đãi" is the official price (promotion wording only).

### Task 6 — coverage before/after + lineage doc ✅ (2026-10-10)
- `scripts/source_coverage.py` summary now prints torque counts per source label (works for the
  old crawl/pdf vocabulary and the new page types). → `reports/coverage_after.csv`.
- New `scripts/coverage_diff.py` → `reports/coverage_diff.csv` (brand × field, grouped sources:
  before crawl/foreign_fallback/local_pdf/estimated vs after vn/oem_web_pdf/foreign, change =
  gained/lost/same).
- Numbers: rows 194 → 190 (−9 pdf-only models, −4 Yamaha pdf duplicates, +9 new Honda/BMW
  models; Panigale New V2 renamed Panigale V2 S). Local-PDF values 13 → 0 per spec field,
  estimates 28 → 0. price 85.6% → 94.7%; weight_type 32.5% → 100%; only loss Aprilia RX/SX 125
  cylinders. ≥200cc: 180 rows, all with torque (oem_vn 135, dealer_vn 40, oem_foreign 3,
  oem_web_pdf 2) — before 184 (crawl 171 incl. 3 foreign, pdf 13).
- `docs/data_lineage.md`: why local PDFs were cut, allowed sources, lineage columns, coverage
  tables, row changes, ≥200cc n, and why the time series is Jun–Jul (dense crawls 21 Jun–29 Jul;
  later dates sparse; only 2 price changes in 24 dates).

### Task 7 — Supabase export files ✅ (2026-10-10, prepare-only)
- User decision: this project only prepares files; the upload to Supabase is done by hand.
- `export_supabase.py` → `export/supabase/`:
  - models 190, price_snapshots 3633 (26 dates, 2026-06-11 → 10-10; official_listed 3301,
    on_request 332; oem_vn 3115, dealer_vn 518), field_sources 1508, v_models_analysis 180.
  - Also `schema.sql`, `seed.sql`, `verify.sql`, `manifest.csv` and `README.md`.
- Checks: validate.py PASS; every snapshot maps to a model; all sources are allowed. The latest
  snapshot equals the canonical price except for 4 Ducati models (FB price backfilled; the site
  shows liên hệ on 10-10).
- October price moves in the snapshots: BMW R 1300 GS 789 → 849 tr, Kawasaki Eliminator 500 and
  Vulcan S ABS (all new model-year pages under the same name), and Yamaha MT-03 129 → 132 tr on
  the same page. Added to docs/data_lineage.md §6.

### Segment fix — Harley Sportster family → cruiser ✅ (2026-10-11)
- harleyvietnam.vn files Nightster, Nightster Special and Sportster S under its "Sport" group
  (group id 2), so they were exported as `sport` — a Harley marketing label, not the cross-brand
  segment (sport = supersport bikes elsewhere). User decision: map them to `cruiser`.
- `scrapers/harley_scraper.py`: group "2" and the nightster/sportster keywords now give
  `cruiser` (new crawls). `build_canonical.py` `SEGMENT_OVERRIDES` fixes the 3 rows already in
  the crawl history — no re-crawl needed.
- Rebuilt without the fix first: identical to the existing canonical (0 diffs). After the fix:
  exactly 3 rows changed (segment_detail sport→cruiser, segment_main sport→cruiser_touring);
  price_history.csv unchanged; validate.py PASS (0 errors). Backup:
  `data/backup_20261011_harley_segment/`. Re-exported `export/platform/`.

### Spec fix — BMW animated-facts parser (kW stored as HP) ✅ (2026-10-12)
- bmw-motorcycles.vn detail pages show key facts as a number + a description, e.g.
  `77` + `kW (105 hp) công suất cực đại`. `_parse_animated_facts` took the number without its
  unit, so F 900 XR was exported with 77 HP (the page says 105 hp). Found by cross-checking the
  hand-saved BMW spec sheet in the platform repo (`data/specs/`).
- `scrapers/bmw_scraper.py`: the power fact is now parsed together with its unit
  (`_parse_power_hp`: published HP wins, kW is converted). Two latent mis-matches in the same
  function also fixed (not in the data — the technical page filled those fields first):
  "kg trọng lượng ..., đầy nhiên liệu" read as tank volume and "lít dung tích bình xăng" read as
  displacement (branch order now weight → tank → displacement), and "3,8 lít/100 km" (fuel
  consumption) read as tank volume. Re-parsing the 5 saved pages in `logs/bmw_*_raw.html` now
  gives the values printed on each page.
- `build_canonical.py` `SPEC_CORRECTIONS` fixes the row already in the crawl history
  (F 900 XR horsepower_hp 77 → 105; source and URL unchanged) — no re-crawl needed.
- Rebuild: exactly 1 cell changed; price_history.csv unchanged; validate.py PASS (0 errors).
  Backup: `data/backup_20261012_bmw_hp/`. Re-exported `export/platform/`.

### Spec fix — Motoplex rounded displacement (Aprilia, Moto Guzzi) ✅ (2026-10-12)
- motoplexsaigon.com product pages show a rounded engine size in the product box ("1100cc")
  and the exact one in the detailed spec list ("Phân khối: 1077cc"). Both scrapers set the box
  value first, so every Aprilia and Moto Guzzi row carried the rounded size (Tuono V4 1100 for
  1077, V100 1100 for 1042, 660 for 659, 850 for 853). Found by the platform's spec cross-check.
- `scrapers/aprilia_scraper.py`, `scrapers/motoguzzi_scraper.py`: the detailed spec list wins;
  the box only fills a missing value. Re-reading the 14 detail pages with the fixed scrapers
  changed displacement only (power and torque identical).
- `build_canonical.py` `SPEC_CORRECTIONS`: the 14 values read from those pages, for the rows
  already in the history. Rebuild: exactly 14 cells changed; price_history.csv unchanged;
  validate.py PASS. Backup: `data/backup_20261012_motoplex_cc/`. Re-exported `export/platform/`.
- Checked and kept: Ninja H2R torque 141.7 Nm is what kawasaki-motors.vn publishes (the global
  figure is 165 Nm) — the crawl copies the VN page faithfully.

### Taxonomy — cross-brand body styles ✅ (2026-10-12)
- Distributors file body style inconsistently: BMW R 18 B ("cruiser") and the Harley Street
  Glide ("touring") are the same kind of bike; sport tourers on 17" wheels (Tracer 9, F 900 XR,
  Tiger Sport) sat in "touring" next to full dressers three to five times their price; the
  Hypermotard was "naked" but the KLX230SM "adventure". User decision: a two-level taxonomy.
- `SEGMENT_OVERRIDES` gains 34 rows following written definitions (comment block in
  `build_canonical.py`): sport_touring, bagger, touring (full dresser), power_cruiser, bobber,
  supermoto, dual_sport; Tiger 850 Sport → adventure; XSR700/900 → retro (Yamaha "Sport
  Heritage", not scramblers). `SEGMENT_MAIN` maps the new styles; supermoto → naked.
- Rebuild: 35 rows changed, only segment_detail / segment_main; validate.py PASS. Backup
  `data/backup_20261012_taxonomy/`. The platform maps these styles to 7 segments.

### Model audit — body styles ✅ (2026-10-13)
- Trigger: the platform showed the Honda CB350 H'ness as naked (Honda VN's own label). All 190
  rows re-checked against the taxonomy definitions and the makers' families (web sources).
- `SEGMENT_OVERRIDES`: CB350 H'ness → classic (same platform as the GB350S; Japan: GB350);
  Benda Napoleon 250/500 → bobber (Benda "NapoleonBob"); WR155R → dual_sport (road enduro).
- Rebuild: exactly 4 rows changed (segment_detail; segment_main for the CB350); validate.py PASS;
  price_history.csv unchanged. Backup `data/backup_20261013_segment_audit/`. Re-exported
  `export/platform/`. The platform links the CB350 H'ness to the GB350S as its successor.

### Re-crawl — availability check ✅ (2026-10-13)
- Full `allbrands.py` run (15 brands, all OK). Every brand listed exactly the same models as on
  2026-10-10: 0 taken down, 0 new; no price changed since 2026-10-10.
- Rebuild: canonical 190 rows (174 continued / 16 discontinued, unchanged); only change is one
  `backfilled_fields` donor date (CFMoto 450SR seat height, still missing on the VN page).
  validate.py PASS. price_history.csv gains the 2026-10-13 snapshot (27 dates). Backup
  `data/backup_20261013_recrawl/`. Re-exported `export/platform/` (price_history 3807 rows).

### Product images (replace the 3D viewer) ✅ (2026-10-13)
- Platform decision: one official image per model instead of the 3D viewer. New
  `crawl_images.py` reads each row's own `source_url` page and takes the main product image with
  per-site rules in `utils/images.py` (og:image only where it was checked by eye); logos,
  default banners and images shared by different model pages are rejected.
- `data/images.csv` → `build_canonical.py` merges `image_url` + `image_source_url` (only an image
  from the row's own page); `validate.py` fails on an image without its page or from a page
  outside the official VN sites; `export_platform.py` appends both columns.
- Result: 177 of 190 models, all 174 models on sale; the 13 without an image are discontinued.
  No site blocks hotlinking. Rebuild changed no other cell; validate.py PASS. Details and the
  visual check: `reports/image_check.md`.


### Re-crawl + Ducati site move ✅ (2026-10-30)
- Full `allbrands.py` (log `logs/recrawl_20261030.txt`). 14 brands: 0 new, 0 taken down. Prices:
  Yamaha XS155R 77 → 79 tr, CFMoto 450MT 165 → 168 tr. Taken down (old model years, already
  superseded on the platform): Honda CB500 Hornet 2023, CBR500R 2024, NX500 2023, Yamaha XS155R
  2025 (Yamaha now lists one XS155R, under the plain name, on the 2025 page).
- **Ducati: ducativietnam.com redirects to ducatiasiapacific.com/vietnam** (Ducati Asia Pacific,
  WordPress), so the old scraper found 0 pages. `scrapers/ducati_scraper.py` rewritten:
  - model list from `/vietnam/wp-json/wp/v2/model`; `PAGES` = road models in series production
    (user decision), `SKIP_PAGES` = family / landing pages, limited and replica editions,
    Desmo MX/enduro, campaign pages; an unknown slug is logged as a warning.
  - per page: "Retail Price (VND)" when shown (8 pages), else on request; the page's own spec tab
    (matched by label) for displacement / power / torque / weight; the rest from the ducati.com
    tech-spec page the VN page links (or one given in `PAGES`), `oem_foreign` with its URL.
  - Scrambler Icon / Icon Dark / Full Throttle / Nightshift from the VN Scrambler page, specs from
    scramblerducati.com (`oem_foreign`), on request.
  - model years from the user's register (`data/specs/All Brand Model.docx` in the platform repo),
    put into the model name like BMW "S 1000 R 2025", so the models now on sale get their own
    key and the rows crawled until 2026-10-13 (no year) stay as discontinued history.
    DesertX Rally keeps its plain name: its ducati.com page is gone, so its specs are backfilled
    from the 2026-10-13 crawl (`backfilled_fields`).
  - Result: 33 Ducati models on sale (was 19), 18 old rows discontinued.
- Other changes: `config/settings.py` base URL; `HOST_PAGE_TYPES` + ducatiasiapacific.com/vietnam
  (oem_vn); `SEGMENT_OVERRIDES` for Hypermotard V2 / V2 SP / 698 Mono Nera (supermoto), Multistrada
  V4 Pikes Peak (sport_touring), Diavel V4 RS (power_cruiser); `utils/canonical.model_key` spells
  '+' as 'plus' (Monster vs Monster+, as the platform slug); `utils/images._ducati` = og:image
  (checked by eye), none for the shared Scrambler page; `crawl_images.check_image` reads the first
  bytes when a server sends no content-type (Ducati's .webp files).
- master rebuilt from the latest snapshot of every brand file (same code as allbrands.py) after a
  `--only ducati` run, instead of a second full crawl. Canonical 222 rows (184 continued / 38
  discontinued), images 186 (179 of 184 on sale), validate.py PASS. The scraper's old-generation
  rule renamed two old Ducati keys (`multistradav4rs`, `scramblericon` → `_2023`, because the new
  rows carry 2026). Backup `data/backup_20261030_recrawl/`. Re-exported `export/platform/`
  (price_history 3991 rows, 28 dates).

### Spec fix — Bonneville T120 / T120 Black power and torque ✅ (2026-11-02)
- Found by the platform's cross-check against the user's register. Triumph VN's T120 pages
  contradict themselves: the spec table says 85 PS / 82 Nm, while the same table gives
  58.8 kW and the highlights above it say 80 PS / 105 Nm. `triumph_scraper` reads the table.
- `SPEC_CORRECTIONS` in `build_canonical.py`: horsepower_hp 78.9 (58.8 kW x 1.341, the page's
  own figure) and torque_nm 105 (the page's highlights) for both models; source and URL
  unchanged. T120 and T120 Black differ only in colour and stay two models (user decision).
- Rebuilt without re-crawling: canonical 222 rows, exactly 4 values changed, price history
  unchanged, validate.py PASS, export/platform re-written. Backup `data/backup_20261102_t120/`.

### Ducati status from the VN model menu ✅ (2026-11-22, user decision)
- A Ducati model not on the current Vietnamese site is discontinued. All 29 pages in
  `DucatiScraper.PAGES` are still published (Monster, Monster+, New DesertX answer HTTP 500), but
  the site's model menu lists 12 models: Diavel V4, Panigale V2 S / V4 / V4 S, Multistrada V2 S /
  V4 S, Streetfighter V2 S / V4 S and the four Scramblers.
- `DUCATI_MENU` in `build_canonical.py` marks the other 21 `discontinued`. Rebuilt without
  re-crawling: 222 rows, exactly 21 cells of `model_status` changed; validate.py PASS;
  price_history.csv unchanged; export/platform re-written. Ducati now 12 continued / 39
  discontinued. Backup `data/backup_20261122_ducati_status/`.
- A future crawl should read the menu instead of the fixed set (the menu links point to
  ducativietnam.com/model/<slug>/).
