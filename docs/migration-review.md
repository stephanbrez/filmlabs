# Notion migration review (plan 11.2)

Migrated 21 labs from `data/snapshots/notion-labs-2024.yaml` on 2026-12-05, following the dating rule in plan 11.1.

| Lab | Status | Prices | Remaining work |
|---|---|---|---|
| Sammy Photo Lab | unverified | 4 dev, 10 scan options | Not checkable (Yelp 403). 35mm High moved to specialty (per-frame 40 MB) - confirm. Check by hand. |
| Bleecker Digital | unverified | 4 dev, 4 scan options | Scans: map JPEG / 25 / 45-48 / 55 / 80 MB options from the site. |
| CRC | unverified | 4 dev, 5 scan options | 35mm B&W Low/High blank in Notion; site 35mm low-res bundle $18.90 - map Med/High tiers to real site options. |
| Quick Color Photo | unverified | 0 dev, 1 scan options | No film prices on site; Notion C-41 Low 18 unconfirmed. |
| Picture House + thesmalldarkroom | checked 2026-12-05 | 4 dev, 6 scan options | Scans: map the site's 5 MB tiers; includes_dev unclear. Max 50 MB scan; -10% uncut; -20% for 7-day turnaround. |
| Griffin Editions | unverified | 4 dev, 4 scan options | Site lists no C-41 or scan prices. Check by hand. |
| The Color House | unverified | 4 dev, 6 scan options | Not checkable (certificate error). Confirm still open; drum-scan prices 20/50/60 need mapping. Check by hand. |
| Eliz Digital | unverified | 4 dev, 8 scan options | Not checkable (Yelp 403). Check by hand. |
| LTI Lightside | checked 2026-12-05 | 4 dev, 6 scan options | Confirm the single 'Film Processing Only' price covers B&W. Scans: site tiers are 18 / 24 / 48 / 80 MB - map sizes and real labels. |
| Nice | unverified | 0 dev, 2 scan options | No prices on homepage. Check by hand. |
| Photo Life | unverified | 4 dev, 4 scan options | Not checkable (Instagram). Check by hand. |
| Luster | unverified | 4 dev, 7 scan options | Not checkable (certificate error). Confirm still open; check by hand. |
| Exposure Therapy | checked 2026-12-05 | 4 dev, 3 scan options | Nothing (all 16 prices confirmed 2026-12-05). |
| NYC Film Lab | unverified | 4 dev, 6 scan options | No prices on services page. Check by hand. |
| Pro Image | checked 2026-12-05 | 4 dev, 6 scan options | Site contradicts itself ('$20 minimum scan price' vs $8 standard JPEG); minimum_charge set to 20 - confirm. Two locations. |
| Accurate Photo | checked 2026-12-05 | 4 dev, 6 scan options | Scans: site standard JPEG mapped to Low; 35mm Medium (22.99/23.99) has no match on the site - decide keep or drop. |
| Photodom | unverified | 4 dev, 3 scan options | Site: developing 'from $8', scans 'from $6' (Noritsu) / 'from $9' (Frontier) vs Notion 12/17/20 - check by hand, then replace tier labels. |
| Contact Photo | unverified | 4 dev, 2 scan options | Site redirected to thefilmlabnyc.com - check for rebrand or merger. Site: 'from $17.25' (dev + scan), developing 'from $7.00'. |
| Kubus Photo | unverified | 4 dev, 4 scan options | Site 35mm $8.50, 120 $7.00 vs Notion. Unsure the page matched the right lab - check by hand. |
| 5R Photo Lab | unverified | 0 dev, 4 scan options | Prices didn't load. Check by hand. |
| B&H | unverified | 4 dev, 8 scan options | Not checkable (403). Check by hand. |

## Notes for the review pass

- Scan option labels Low/Medium/High are Notion tiers; replace them
  with each lab's real options and file sizes (plan 11.2).
- `includes_dev` is `unknown` everywhere; confirm per lab and per option.
- Dropped per plan 11.3: Duggal, NYC Photo Lab, PhotoReal.
- LTI Lightside: B&W developing price is an assumption (see its notes).
- Pro Image: minimum_charge 20 comes from the site's '$20 minimum scan price'.
- `equipment.yaml` is built from the Notion Equipment database; id mapping in
  `scripts/notion-equipment-ids.txt`. Scanner refs are set only where a lab
  note names the machine; assign the rest during review.
- Coordinates are filled by `scripts/geocode.py` (Nominatim).
