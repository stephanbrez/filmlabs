# Notion migration review (plan 11.2)

Migrated 21 labs from `data/snapshots/notion-labs-2024.yaml` on 2026-12-05, following the dating rule in plan 11.1.

| Lab | Status | Prices | Remaining work |
|---|---|---|---|
| Sammy Photo Lab | reviewed 2026-12-08 | hand-maintained | Manual verification needed: no website of its own (Yelp blocks bots); phone +1 212-995-9890 from its Google Maps listing. Prices unconfirmed. |
| Bleeker Digital Solutions | manually verified 2026-12-25 | hand-maintained | Renamed from Bleecker Digital; added hours, readings, notes, mail-in and print/contact details. |
| CRC | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Quick Color Photo | reviewed 2026-12-08 | hand-maintained | Site lists no film services at all (print lab; price-list page checked 2026-12-08). Confirm by phone (212-253-5071) or drop per plan 11.3. |
| Picture House + thesmalldarkroom | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Griffin Editions | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| The Color House | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Eliz Digital | verified 2026-12-17 | hand-maintained | Counter price-list photo (submission PRaljoQ): Standard 35mm Color, Hi-res 35mm/120 Color and B&W. Develop-only not listed; 2024 prices retained. |
| LTI Lightside | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Nice Film Club | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Photo Life | reviewed 2026-12-08 | hand-maintained | Manual price check needed: no prices anywhere (order form lists tier names only). Alive and moved to 996 Nostrand Ave; contact info confirmed 2026-12-08. |
| Luster | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Exposure Therapy | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| NYC Film Lab | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Pro Image | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Accurate Photo | manually verified 2026-12-19 | hand-maintained | Added phone, hours, delivery, turnaround fixes, per-frame 120 sizes, TIFF/CD-USB add-ons, hi-res options, grouped notes. |
| Photodom | verified 2026-12-29 | hand-maintained | Base prices set as exact; membership discounts moved to notes. Frontier TIFF add-ons removed (JPEG only); FAQ resolution tiers and service details added to notes. |
| The Film Lab by Contact Photo | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| Kubus Photo | reviewed 2026-12-08 | hand-maintained | see data/labs/ (migration no longer regenerates it) |
| 5R Photo Lab | reviewed 2026-12-08 | hand-maintained | Manual price check needed: site pricing page is under construction ('call for pricing'). Contact info confirmed 2026-12-08. |
| B&H | manually verified 2026-12-19 | hand-maintained | 120 scan sizes corrected and CD/DVD added to delivery (submission zEaZ1e0, 2026-12-17). |

## Notes for the review pass

- Dropped per plan 11.3: Duggal, NYC Photo Lab. PhotoReal stays on the
  manual verify list (still operating per the site owner, 2026-12-08) but
  its Notion row was empty - no address, website or prices to migrate;
  verify in person, then add a lab file.
- The 2026-12-08 review pass confirmed every reviewed lab against its own
  site; labs with 'Remaining work' below need a human (prices posted in
  store only, blocked sites, or unpublished prices). The Phase 3 contact
  form accepts price-list/receipt photo uploads (plan 8.1) - the in-store
  labs (B&H, Sammy) are prime targets for it.
- `equipment.yaml` is built from the Notion Equipment database; id mapping in
  `scripts/notion-equipment-ids.txt`.
- Coordinates are filled by `scripts/geocode.py` (Nominatim).
