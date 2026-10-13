# Image check (2026-10-13)

One official image per model, replacing the 3D viewer of the project description (platform
decision 2026-10-13). Produced by `crawl_images.py` → `data/images.csv`, merged into
`data/canonical_master.csv` as `image_url` + `image_source_url` by `build_canonical.py`.

## Rules

- The image is read from the row's own `source_url`, the official page the specifications came
  from (brand VN site or official VN dealer). No search engine, news site or other model's page.
- One extractor per site in `utils/images.py`, because each site marks its product image
  differently. Brands without a rule use the page's declared preview (og:image), which was
  checked by eye for each of those brands.
- A declared preview that is a logo or default banner is rejected, and so is an image shown on
  several different model pages (a site-wide picture). When an old model's page now shows its
  successor, only the model still on sale keeps the image.
- No page or no recognisable product image → null.
- Each image is loaded once with a foreign `Referer`, as a browser on the platform's domain
  would, to see whether the site blocks hotlinking.

## Coverage

| Brand | Models | With image | How the image is found |
|---|---|---|---|
| Triumph | 30 | 30 | og:image |
| Kawasaki | 27 | 22 | studio colour photo; else the gallery photo captioned with the model name |
| Yamaha | 27 | 24 | active colour in the colour picker |
| Honda | 21 | 18 | first frame of the 360° viewer / colour viewer (the wordmark next to it is skipped) |
| Ducati | 19 | 19 | model menu entry linked to the page, closest title for trims sharing a page |
| Harley-Davidson | 19 | 19 | product cut-out whose alt text is the model name (dealer site) |
| BMW | 18 | 16 | og:image |
| Aprilia | 9 | 9 | og:image (Motoplex dealer; images carry the dealer's badge) |
| Moto Guzzi | 5 | 5 | og:image (Motoplex) |
| Royal Enfield | 5 | 5 | first studio shot of the colour carousel; newer template: spec hotspot image |
| Benda, Brixton, CFMoto, QJ Motor, Voge | 10 | 10 | first image of the MForce product gallery, original size |
| **Total** | **190** | **177** | |

All 174 models on sale have an image. The 13 without one are discontinued:

- 5 pages taken down (BMW R 18 Transcontinental, S 1000 R 2022; Honda CB350 H'ness, CB650R 2024,
  CBR650R 2024);
- 5 Kawasaki pages still online but without a product photo (KLE500, KLX230R / S / SM, Vulcan S);
- 3 Yamaha pages that now show the 2026 successor (MT-07, MT-09, MT-09 SP 2023).

## Hotlinking

No site refused the foreign `Referer`: all 177 images load directly (125 PNG, 39 JPEG, 16 WebP).
The platform can show them by URL; no copy to Supabase Storage is needed today. `crawl_images.py`
marks an image `hotlink_blocked` if that changes, and it is then still merged (the platform must
store a copy).

## Visual check

Contact sheets of all 177 images were checked by eye: every image shows the model it is
attached to. Notes:

- Kawasaki Ninja 500, Ninja 650, Z500, Z900RS SE, Z H2 SE, KLE500 SE: riding or studio-scene
  photos, not cut-outs; the right bike, a different style from the rest.
- Motoplex images (Aprilia, Moto Guzzi) carry the dealer's small badge in the top-left corner.
- BMW images are scene photos (the bike in a setting), 1920–2560 px and 330 KB–1.7 MB; the
  platform should not use them as list thumbnails at full size. bmw-motorcycles.vn refuses a
  bare `User-Agent: Mozilla/5.0` (connection reset) but serves a normal browser user agent, so
  real visitors are not affected; a server-side copy job must send a full browser user agent.
