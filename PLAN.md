# filmlabs: Project Plan

A community resource for finding and comparing film photo labs in a city:
where they are, what they charge, what equipment they use, and how their
prices change over time. Open source (MIT) so anyone can fork it for their
own city. **New York City is the first instance** (`filmlabs.nyc`).

Status: **Phase 2 (site MVP) implemented**; Phase 1 (data foundation) and
Phase 0 (setup) done. Phase 2b (standard comparison) implemented.
**Phases 2c (scan size and depth) and 2d (scan guide) planned**, to be
done before Phase 3.
This document is the reference for sign-off; change it before changing
the code.

---

## 1. Decisions so far

| Topic | Decision |
|---|---|
| Source of truth | YAML files in this repo, one per lab. Notion is retired after migration. |
| Repository | `filmlabs` on GitHub. Every data change arrives as a pull request. |
| Licence | Code: MIT. Data (`data/`): CC BY 4.0, so reusers must credit the project. |
| Other cities | Nothing city-specific in the code; city details live in `city.yaml` (6.0). A new city forks the repo and replaces `city.yaml` and `data/`. |
| Contact info | Phone and opening hours per location; email and Instagram per lab. |
| Site hosting | Own Vultr server (section 3.1). |
| Domain | `filmlabsnyc.com` (decided 2026-12-07: cheaper, no NYC nexus paperwork, and the pattern generalises to other cities' forks; `.nyc` can be added later with a 301 redirect). |
| Turnaround | Per process (C-41, B&W, E-6), on each developing entry. |
| E-6 | Supported from the start: data, job picker and form. |
| Contributions | A Tally form (add a lab / update a lab), turned into pull requests by an automated process. |
| Design | "Contact sheet" direction (section 4). |
| Map coordinates | Looked up once per location and stored in the lab file. |
| Scan comparison | Store each lab's real scan options; the site calculates cheapest, best and size class. |
| Standard comparison | Lab files record offers as the lab sells them (bundles or separate prices). Every comparison on the site uses **standard quotes** calculated from them (6.5.1), never the raw options. Decided 2026-12-08. |
| Menu modelling | One lab product = one scan option; prices that differ by format, process or frame size are variants of it (6.6). |
| Scan size | Size class (S/M/L/XL) is **our** scale, never the lab's tier name. Lab files record size in the lab's own units (pixels, MP, short side, DPI, file size); the site converts every one to megapixels per frame, with a confidence level, and never overstates (6.5.2). Decided 2026-12-09. |
| File depth | Bit depth is a **separate measure** from size (8-bit JPEG · 8-bit TIFF · 16-bit TIFF / raw), never merged into one quality score: size decides how big you can print, depth how far you can edit. Decided 2026-12-09. |
| Explaining scans | The scan guide is a main resource and part of the site's value: it explains how labs list scans and how we convert them, and every size class on the site links to it (2.3). |
| Specialty scans | Drum, Flextight/Imacon, flatbed, scanner rental: kept separate from roll scans, never in the roll price comparison. |
| Sheet film | Light per-lab field (develops which processes, sizes, price per sheet). Not in the price comparison. |
| Price history | Every price is a list of dated readings. The 2024 Notion data is the first reading. |
| Validation | One Python (Pydantic) schema; automated checks must pass before any merge. |

---

## 2. Pages

| # | Path | Phase | Purpose |
|---|---|---|---|
| 1 | `/` | 2 | **Lab finder.** Map + list (side by side on desktop, toggle on mobile), plus a table view. Job picker and filters. |
| 2 | `/labs/[slug]` | 2, 2b | **Lab detail.** Locations with a small map, phone, opening hours ("open now"), email, Instagram, the **standard price grid** (2.4, Phase 2b), the lab's own menu ("as listed by the lab"), specialty scans, sheet film, equipment, delivery, notes, last-verified date, "report outdated info" link. |
| 3 | `/guides/scans` + question pages | 2, 2d | **Understanding scans.** Guide hub with the calculator, one page per question, and the lab translation table (2.3). `/guides/scan-resolution` (Phase 2) redirects to the hub. |
| 4 | `/equipment` | 4 | **Equipment glossary.** What each scanner/processor is, why it matters, which labs have one. |
| 5 | `/about`, `/contribute` | 3 | How the data is collected, disclaimer, link to the form. |
| 6 | `/compare` | 4 | **Compare labs.** 2–4 pinned labs side by side (2.5). |

### 2.1 Lab finder: job picker

The main feature. The user describes a job and every lab shows its total
price for that job.

- **Format:** 35mm · 120 (optional frame size: any, 645, 6x6, 6x7, 6x9)
- **Process:** C-41 · B&W · E-6
- **Scan:** none (develop only) · cheapest · best · at least size class
  M / L / XL
  - *cheapest* = the lowest **total** (developing + scan) for the job,
    trying every way the lab sells it (6.5.1); never the lowest scan
    option price on its own.
  - *best* = the highest size class the lab offers for the job (then the
    larger megapixels, then the higher file depth); price only breaks
    ties (lowest wins). Never "the most expensive option". Uses the
    lower reading when the size is a range (6.5.2).
  - *at least M / L / XL* = the lowest total among scans of that class or
    above, judged by the lower reading; estimated (≈) classes count and
    keep their marker.
- **Depth** (optional filter): any · TIFF or better · 16-bit only.
  Scans whose depth is unknown don't match "16-bit only".
- **Sort:** total price · price per megapixel · distance (if location
  shared). Price per MB is not offered: compressed files make it
  misleading (6.5.2).

Each lab shows: total price as "dev + scan = total" (2.2), the matching
scan option's name, size class with its confidence and megapixels
(2.2), file depth, and "last verified" age. Labs that can't do the job are hidden or
greyed out (user toggle).

**Filters:** area (borough in NYC), open now, turnaround, delivery method,
and specialty chips
(Drum · Flextight/Imacon · Flatbed · Scanner rental · Develops sheet film).

### 2.2 How prices are displayed

| What the data says | Lab page | Finder list |
|---|---|---|
| One price, all frame sizes | "$18 · same price for every frame size" | $18 |
| Different price per frame size | Small table, one row per frame size | Price for the chosen frame size, or "$15–22" with a note when "any" |
| Lab doesn't say | "$18 · lab doesn't say if frame size matters" ⓘ | $18 ⓘ |
| Size not published | "Not published" badge | "—" for MB and class |
| Developing included? unknown | Warning ⓘ on the total | Total marked "may exclude developing" |
| Lab publishes only a minimum ("from $8") | "from $8" | "from $8", sorted by $8, marked ⓘ |
| Developing and scan sold separately | "dev $8.50 + scan $10 = $18.50" | Same breakdown under the total |
| Bundle (scan includes developing) | "bundle $18.90 (dev $8.50 + scan $10.40 implied)" ⓘ | "dev $8.50 + scan $10.40* = $18.90", * = implied |
| Bundle, lab has no separate developing price | "bundle $18.90 · dev not sold separately" | "$18.90 bundle" |
| Bundle costs more than buying separately at the same lab | Note: "Buying developing and scan separately is $0.40 cheaper" | The cheaper way is used for the total (6.5.1) |

**Scan size and depth** (rules in 6.5.2):

| Confidence | Shown as | Example |
|---|---|---|
| exact (pixels or MP published, or a sample file) | class · MP | "M · 6.1 MP" |
| converted (short side or DPI published) | class · MP · basis | "M · 7.7 MP · from 2400 DPI" |
| estimated (short-side estimate for another frame size) | ≈class | "≈M · estimated from the 35mm size" |
| range (TIFF file size, depth unknown) | class range | "M–L · 8- or 16-bit" |
| unknown | "Size not published" | ⓘ says what the lab does publish ("tier name only") |

Depth is shown next to it: "8-bit JPEG", "8-bit TIFF", "16-bit TIFF",
"raw" or "TIFF, depth unknown". Every size class on the site has an ⓘ
showing the conversion ("Lab lists: 2400 DPI → 7.7 MP → M") and links to
the matching scan guide page (2.3).

Ranges are never shortened to a single "from" price. "From" appears only
when the lab itself publishes a minimum (6.2). An **implied** price
(bundle minus the lab's own developing price) is always marked as
calculated and never shown as if the lab published it.

### 2.3 Scan guide: "Understanding scans"

Phase 2 built the calculator at `/guides/scan-resolution`. Phase 2d makes
the guide a main resource: most photography sites never explain how
labs' scan listings relate, and this site's comparison depends on it.

**Calculator** (on the hub). Inputs: any unit a lab publishes (pixel
dimensions, megapixels, short or long side in px, DPI, or file size with
file type and bit depth), film format and frame size. Outputs: pixel
dimensions, megapixels, size class with its confidence, file depth, and
largest print at 300 and 200 DPI matched to standard print sizes. A
second mode, **"What depth is this TIFF?"**, takes pixels + file size and
returns the bit depth (6.5.2 rule D3). Uses the same `derive` functions
that classify lab scans, so the guide and the site can't disagree. The
Notion tables stay as test cases.

Keeps the existing headline: *"For any use other than archival, 55 MB or less
for 35mm will be fine."*

**Pages.** Hub `/guides/scans` (size classes, size vs depth in brief,
calculator), then one page per question people search, each with its
own title and description:

1. Size classes and what you can print from each.
2. How labs list scan sizes (pixels, MB, DPI, "4K") and how each converts;
   why a "4K" 6x6 and a "4K" 6x9 are different sizes.
3. Bit depth: why it's separate from size; a bigger 8-bit scan vs a
   smaller 16-bit scan, and when each is better.
4. Why file size misleads: JPEG compression, using real lab examples with
   the same pixels and different file sizes.
5. Lab translation table: every lab's own scan names against our scale
   (lab, "lab calls it", class per format with MP, depth, confidence).

**Rules for the guide:**

- Every technical claim is sourced or shown as a worked calculation, and
  worded precisely (e.g. "the baseline JPEG files labs deliver are 8-bit
  per channel").
- Every lab example and the translation table are generated from the
  lab files by `derive`; a test checks that every number on the guide
  pages equals `derive`'s output.
- Uncertain cases are shown as uncertain ("M–L, here's why"), never
  rounded to a confident class.

**Pointing out the value on the site:**

- Finder: one line under the title, generated from the data, e.g.
  *"Labs call their scans Low, Large, 25 MB or 4K. We convert every one
  to the same scale, so West Lab's 'Large' and Gowanus's 'Hi-res' are
  both class M."* + "How we compare scans →".
- Every size class marker shows its conversion and links to the guide
  (2.2).
- Lab page grid: "The lab calls it" beside "We measure it" (2.4).
- `/about` (Phase 3): a "What this site adds" section (one size scale,
  depth kept separate, confidence shown).
- Header nav label "Understanding scans" (was "Scan guide").

### 2.4 Lab page: standard price grid (Phase 2b)

Same layout on every lab page, so any two lab pages can be compared at a
glance. Built only from standard quotes (6.5.1).

- Rows: one per format × process the lab develops (35mm C-41, 35mm B&W,
  35mm E-6, 120 C-41, …). For 120, one row per frame size if prices
  differ, otherwise one row with "all frame sizes".
- Columns: **Dev only** · **S** · **M** · **L** · **XL** (size class).
- Each cell: the cheapest total for that job in mono, with "dev + scan"
  underneath (13px), the file depth, and the scan option's label as a
  tooltip/ⓘ ("The lab calls it: High · We measure it: M · 6.1 MP").
  "—" when the lab doesn't offer it. "from", "implied", "may exclude
  developing" and ≈ (estimated size) markers as in 2.2.
- A scan whose size range spans classes sits in the column of its lower
  reading, marked with the range (6.5.2).
- A scan with no size information goes in a final **Unknown size**
  column, never guessed into a class.
- Below it, the section **"As listed by the lab"**: the lab's real
  developing and roll-scan tables (4.4) with the lab's own labels and
  sources, for checking against its website.

### 2.5 Compare labs (Phase 4)

- Pin 2–4 labs from a lab frame, the table view or a lab page ("+ Compare"
  toggle button). Pinned labs are kept in the URL
  (`/compare?labs=crc,exposure-therapy`) so a comparison can be shared.
- One column per lab. Rows: the standard price grid (2.4) flattened to
  one row per format × process × size class, with the cheapest cell in
  each row marked (outline + "lowest" text, never colour alone).
- Then rows that aren't price: turnaround per process, scanner(s),
  file type and bit depth per size class, delivery methods, minimum
  charge, specialty scans, sheet film, area, "open now", last verified,
  and **data completeness** (share of standard cells with a known price).
- A job picker at the top (same as the finder) can narrow the rows to one
  job.
- On phone, the lab columns scroll sideways with the row labels fixed.

---

## 3. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Site | **Astro** + TypeScript, static output | Fast, cheap, one page per lab generated automatically. |
| Interactive parts | Astro islands (Preact) | Only the map, finder and calculator ship JavaScript. |
| Map | **MapLibre GL** + OpenFreeMap tiles | Free, no API key. Muted base style. |
| Filtering | In the browser | About 25–50 labs; no search backend needed. |
| Data tooling | **Python 3.12+ with `uv`**, Pydantic | Schema, validation, migration, submission processing, exports. |
| Hosting | Own Vultr server, static files | Full control; the site is plain files, so no app server is needed. |
| Forms | Tally | Free, file uploads, API access. |
| Automation | GitHub Actions | Validation, submission processing, deploys, stale-price checks. |

### 3.1 Hosting on Vultr

- The site builds to static files in GitHub Actions; nothing is built on the
  server.
- On merge to `main`, a deploy job copies the build to the server over SSH
  (rsync) into a new release folder, then switches a `current` symlink, so a
  failed copy never leaves a half-updated site and rollback is one command.
  The web server serves `current/` through a symlinked docroot.
- Decided in Phase 0: the server is an existing Vultr machine running
  CyberPanel (OpenLiteSpeed); the deploy identity is the site's CyberPanel
  user, enabled for SSH with a dedicated GitHub Actions key. HTTPS comes
  from CyberPanel's Let's Encrypt issuance once DNS points at the server.
- The deploy uses a dedicated SSH key and user that can only write to the
  site folder; the key is stored as a GitHub Actions secret.
- Submission processing and the stale-price check run in GitHub Actions,
  not on the server.

---

## 4. Design: contact sheet

Written as text so a build agent without vision can follow it exactly.
Visual mockups for people (and for visual verification):
<https://claude.ai/artifact/9fE382TrRLrn1huvUKMmPY> (lab finder on desktop,
lab page, lab finder on a phone; private to the owner until shared). Their
source is copied into `docs/design/mockups/` (readable markup, not site
code; see its README). Where this text and the mockups disagree, **this
text wins**.

### 4.1 Idea

A photographer's contact sheet: black film strips on photo paper, with
edge printing (frame numbers in amber) and a grease pencil marking the
chosen frame. Each lab is a frame; the selected lab gets the grease-pencil
mark. Precise and functional, not nostalgic decoration.

### 4.2 Design tokens

Put these in one file (`site/src/styles/tokens.css`) as CSS custom
properties; components use only tokens, never raw values.

| Token | Value | Use | Contrast (checked) |
|---|---|---|---|
| `--paper` | `#F4F2EC` | Page background | |
| `--paper-hi` | `#FBFAF6` | Inside frames, cards, inputs | |
| `--film` | `#141414` | Film strips, frames, primary text | 16.5:1 on paper |
| `--ink-2` | `#3A3732` | Secondary text | 11.3:1 on paper-hi |
| `--ink-3` | `#5E5A52` | Labels, captions | 6.1:1 on paper |
| `--rule` | `#D8D3C7` | Dividers | decorative |
| `--rule-2` | `#BDB8AD` | Unselected chip borders | decorative |
| `--edge` | `#E8A33D` | Edge-print text on film | 8.5:1 on film |
| `--edge-dark` | `#8B5A12` | Edge-style text on paper | 5.3:1 on paper |
| `--pencil` | `#C8202A` | Selection, active filters, report link | 5.1:1 on paper |
| `--stale` | `#A4161E` | "checked 2 yrs ago" | 7.4:1 on paper-hi |
| `--fresh` | `#2F6B3A` | "checked today", "Open now" badge bg | 6.1:1 / 6.4:1 with white |
| `--mid` | `#6E6A61` | Middle-price markers | 5.4:1 with white |

- **Fonts:** Archivo (500, 700, 800) for all text; IBM Plex Mono (400, 500,
  600) for every price, number, date, distance, file size and edge print.
  Self-host both (no Google Fonts request at runtime).
- **Type scale:** 52px page title (lab name) · 34px finder title (28px on
  phone) · 22px section title · 20px lab name in card (18px phone) · 26px
  total price in card (22px phone) · 15–16px body · 13px meta · 11–12px edge
  print (letter-spacing 1px, uppercase). Line height 1.05 for titles, 1.5
  for body. Nothing below 11px; body never below 15px.
- **Spacing:** 4px base. Common steps 8 / 12 / 16 / 20 / 28 / 32px. Page
  side padding 32px (16px on phone). Max content width 1200px on the lab
  page.
- **Borders and radius:** frames are solid `--film`, 10px wide (8px on
  phone). Controls use 1.5px `--film` borders and 4px radius; chips are
  fully rounded. No shadows anywhere.
- **Sprocket holes:** a repeating row of `--paper` rectangles 16×10px,
  2px radius, 14px apart, on `--film`, above and below the site header.
  Decorative: `aria-hidden`.

### 4.3 Components

| Component | Spec |
|---|---|
| **Site header** | Film strip: sprocket row · wordmark "filmlabs" (800, 30px, paper) + ".nyc" in `--edge` (the suffix comes from `city.yaml`) · tagline in mono 13px `--edge` · nav right: Labs, Understanding scans (was "Scan guide"), Equipment, and an `--edge` filled button "Add or update a lab" · sprocket row. Phone: wordmark + 44px menu button only. |
| **Lab frame (card)** | Whole card is one link to the lab page. `--film` background, 10px side/bottom padding. Top edge-print row (mono 11px `--edge`): `▸ 01` left, AREA in caps centre, `01A` right; the number is the list position. Inside, `--paper-hi`, 14×16px padding, 2-column grid: left name (20px 700) + address (14px `--ink-3`); right total (mono 26px 600) + breakdown "dev $7.99 + scan $10.99" (mono 12px). Bottom row, wrapping: scan option name, file size, turnaround, "checked N ago" in `--fresh` (< 6 months) or `--stale` (≥ 12 months), `--ink-3` between. |
| **Selected frame** | 3px `--pencil` outline, 6px offset. Same mark on its map marker. Never colour alone: the selected frame also gets `aria-current="true"`. |
| **Segmented control** | Job picker groups (Film, Process, Scan). Bordered 1.5px `--film`, 4px radius; options are real buttons, min 40px tall; selected = `--film` bg + `--paper` text. Group label 13px `--ink-3` on the left. |
| **Filter chip** | Toggle button, 36px min height (44px on phone), 18px radius. Off: 1.5px `--rule-2` border, `--ink-2` text. On: 2px `--pencil` border and text. Specialty chips start with ◆. |
| **Price** | Always mono, never wraps, right-aligned in tables. "from $18" for `kind: from`. Ranges "$15–22". Unknown is "—" with an ⓘ explaining why. |
| **Map marker** | Label showing the job total (mono 13px 600, 4×8px padding), anchored bottom-centre on the location. Three tones by price third: lowest = `--film` bg; middle = `--mid` bg; highest = `--paper-hi` bg with 2px `--mid` border. ◆ prefix for specialty scanning. Legend box bottom-left explains both. Selected = pencil outline. |
| **Map** | MapLibre with a greyscale style (land ≈ `#ECE9E2`, water ≈ `#CFD6D8`, roads ≈ `#D8D3C7`), inside a 10px `--film` frame. |
| **Section frame** (lab page) | Same as a lab frame, with the section name in the edge print ("▸ 01 DEVELOPING 01A") and an h2 inside. |
| **Data table** | Header 12px `--ink-3`; cells 15px with 10×12px padding and 1px `#E2DED4` bottom rule; price and change columns mono and right-aligned; scrolls sideways inside its box on narrow screens. Price change in `--stale` 13px mono, e.g. "+$0.49 since Oct 2024". |
| **Info card** | 1.5px `--film` border, `--paper-hi`, 16×18px padding; used for Specialty scans, Sheet film, Equipment & delivery; empty states invite contributions ("None listed. … Tell us."). |
| **Badges** | "Open now": `--fresh` bg, white 600 text, 3px radius. "Closed now": `--film` bg, paper text. |
| **Report link** | 2px `--pencil` border and text, 3px radius, bold 14px, min 44px tall. |

### 4.4 Layouts

**Lab finder, desktop (≥ 1024px):**

```text
┌───────────────────────────────────────────────────────────────────────┐
│ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮   (film) │
│ filmlabs.nyc  24 labs · …      Labs  Understanding scans  Equip [Add/upd]│
│ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮ ▮         │
├───────────────────────────────────────────────────────────────────────┤
│ What does your roll cost?                                    (h1)      │
│ Film [35mm|120]  Process [C-41|B&W|E-6]  Scan [None|Cheapest|Best|≥M]  │
│                                                      Sort [Total ▾]    │
│ (Borough) (Open now) (≤2 days) (Email) (◆Drum) (◆Flextight) (◆Flatbed)…│
├──────────────────────────────┬────────────────────────────────────────┤
│ 14 labs can … · List/Map/Table│ ┌────────────────────────────────────┐ │
│ ┌──────────────────────────┐ │ │                                    │ │
│ │▸01   CROWN HEIGHTS   01A │ │ │      map, 10px film frame,         │ │
│ │ Photo Life       $12.00  │ │ │      price markers                 │ │
│ │ 922 Nostrand  dev+scan   │ │ │                                    │ │
│ │ Low scan · — · checked … │ │ │ ┌legend┐                           │ │
│ └──────────────────────────┘ │ │ └──────┘                           │ │
│ … one frame per lab …        │ └────────────────────────────────────┘ │
└──────────────────────────────┴────────────────────────────────────────┘
  list column: flex 1 1 560px, max 640px      map: flex 999 1 560px, 900px tall,
                                              sticky while the list scrolls
```

**Lab finder, phone (< 640px):** header (wordmark + menu) · h1 · one
full-width dark button summarising the job ("35mm · C-41 · cheapest scan",
"Change" in `--edge`) that opens the job picker as a bottom sheet · a
sideways-scrolling row of chips (Filters · N, Open now, Sort) · a List | Map
segmented switch · "N labs … can do this job" · lab frames, full width, with
distance when location is shared. The map replaces the list when "Map" is
chosen; it is never squeezed beside it.

**Between 640 and 1024px:** list above, map below at 420px tall, with a
"Show map" anchor link at the top.

**Lab page (fluid, content max 1200px):**

```text
header (as finder)
← All labs
┌ intro (flex 999 1 520px) ────────────────┐ ┌ side (flex 1 1 320px) ─┐
│ WILLIAMSBURG · BROOKLYN   (edge-dark)     │ │ mini map, film frame   │
│ Exposure Therapy                 (52px)   │ ├────────────────────────┤
│ [Open now] address · phone                │ │ Prices last checked    │
│ website · Instagram · email               │ │ 5 Dec 2026 · today     │
│ hours table · "Hours checked: date"       │ │ Source: lab website    │
└───────────────────────────────────────────┘ │ [Report outdated info] │
                                              └────────────────────────┘
┌ ▸01 PRICES 01A ─────────────────────────────────────────────────────┐
│ standard price grid (2.4)                                            │
│ Film·Process | Dev only | S | M | L | XL | Unknown size              │
└─────────────────────────────────────────────────────────────────────┘
As listed by the lab   (h2, then the lab's own menu)
┌ ▸02 DEVELOPING 02A ─────────────────────────────────────────────────┐
│ Film | Process | Price | Change | Turnaround                         │
└─────────────────────────────────────────────────────────────────────┘
┌ ▸03 ROLL SCANS 03A ─────────────────────────────────────────────────┐
│ Option | Bundle? | Film | File size | Size class | Price | Change    │
└─────────────────────────────────────────────────────────────────────┘
[Specialty scans] [Sheet film] [Equipment & delivery]  (cards, wrap)
```

Sections with variant prices (several formats, processes or frame sizes)
show one table row per variant, under one option label (never the label
repeated as separate options). Sections with no data show an info card inviting a submission
instead of an empty table.

### 4.5 Behaviour and accessibility

- Every control is a real `<button>`, `<a>`, `<select>` or `<input>` with a
  label; visible focus ring (2px `--pencil`, 2px offset).
- Touch targets ≥ 44px on phone.
- The list is the accessible version of the map: markers are buttons that
  select the matching frame and scroll it into view; selecting a frame
  highlights its marker.
- Job picker and filters are kept in the URL query string so a search can
  be shared.
- Colour is never the only signal: price tone also shows as the number,
  freshness as text ("checked 2 yrs ago"), selection as an outline plus
  `aria-current`.
- One motion only: the selected frame's outline draws in (150ms); none
  under `prefers-reduced-motion`.

### 4.6 Verifying the build against the design

The build agent can't see; checks are split:

- **Build agent (text checks):** tokens file exists and components use
  only tokens; automated accessibility check (axe) passes with no serious
  issues on `/`, one lab page and the guide; no horizontal scroll at 360px
  width; every number on a lab page matches its YAML.
- **Visual check (vision-capable model or a person):** screenshots at
  1440px and 390px wide of `/` and one lab page, compared with the mockups
  above and with sections 4.2–4.4. Differences go back to the build agent
  as written fixes.

---

## 5. Repository layout

```text
filmlabs/
├─ PLAN.md
├─ README.md                     # includes "start your own city"
├─ LICENSE                       # MIT (code)
├─ LICENSE-DATA                  # CC BY 4.0 (everything in data/)
├─ city.yaml                     # this instance's city settings (6.0)
├─ pyproject.toml                # Python tooling (uv)
├─ uv.lock
├─ src/
│  └─ filmlabs/                  # importable Python package
│     ├─ __init__.py
│     ├─ schema.py               # Pydantic models (single source of truth)
│     ├─ derive.py               # size, depth, totals, price per MP
│     ├─ validate.py             # schema + cross-file checks
│     ├─ ingest/                 # form submission -> pull request
│     ├─ export.py               # JSON Schema, TS types, SQLite, site JSON
│     └─ cli.py
├─ tests/
│  ├─ unit/
│  └─ fixtures/                  # valid / invalid lab files
├─ docs/
│  └─ design/mockups/            # copies of the canvas mockups (reference)
├─ scripts/                      # one-off: Notion migration, geocoding
├─ examples/
│  └─ example-city/              # tiny fake city so a fresh fork runs
│     ├─ city.yaml
│     └─ data/
├─ data/                         # this instance's data (NYC)
│  ├─ labs/<slug>.yaml           # one file per lab
│  ├─ equipment.yaml
│  └─ snapshots/                 # frozen historical records, never edited
│     └─ notion-labs-2024.yaml
├─ site/                         # Astro project
│  ├─ package.json
│  └─ src/
└─ .github/workflows/
```

---

## 6. Data format

### 6.0 City settings

Everything city-specific lives here, so the code never mentions NYC.

```yaml
# city.yaml
name: New York City
short_name: NYC
site_url: https://filmlabs.nyc
map: { center: [40.73, -73.97], zoom: 11 }
bounds: [[40.49, -74.27], [40.92, -73.68]]  # validation: coordinates
area_label: Borough                          # what "area" is called here
areas: [manhattan, brooklyn, queens, bronx, staten-island]
currency: USD
locale: en-US
units: in                 # in | cm, for print sizes in the calculator
timezone: America/New_York # for "open now"
phone_region: US          # default country for phone validation
form: { tally_id: "…" }
```

**Starting a new city:** fork, replace `city.yaml` and `data/` (start from
`examples/example-city/`), set up the form and hosting, deploy.

### 6.1 Lab file

Illustrative example only; values are not real prices.

```yaml
# data/labs/example-lab.yaml
name: Example Lab
status: open                      # open | closed | unverified
website: https://example.com/film
contact:
  email: lab@example.com
  instagram: examplelab           # handle, no @ or URL
locations:
  - address: 123 Example St, Brooklyn, NY 11211
    area: brooklyn                # one of city.yaml areas
    lat: 40.7140
    lng: -73.9580
    phone: "+17185550100"         # stored in international format
    hours: "Mo-Fr 10:00-19:00; Sa 11:00-17:00; PH off"
    hours_verified: 2026-12-05
delivery: [download, email, usb]  # download | email | usb | cd | ftp
minimum_charge: 20                # optional, per order
notes: Cash only.

# Shorthand prices (a bare number) take this date and source.
prices_as_of:
  date: 2026-12-05
  source: { type: website, url: https://example.com/film }

developing:
  - format: 35mm
    process: c41                  # c41 | bw | e6
    price: 8
    turnaround: same-day          # same-day | 1d | 2d | ... per process
  - format: "120"
    process: bw
    price: 10
    turnaround: 3d
  - format: 35mm
    process: e6
    price:                        # lab only publishes a minimum
      - { amount: 14, kind: from, date: 2026-12-05,
          source: { type: website, url: https://example.com/film } }
    turnaround: 5d

roll_scans:
  - label: Standard               # the lab's own name
    formats: [35mm, "120"]
    processes: [c41, bw]
    includes_dev: true            # true | false | unknown
    billing: per_roll             # per_roll | per_frame
    file_type: jpeg               # jpeg | tiff | raw
    resolution:                   # as the lab publishes it (6.2)
      pixels: [3024, 2005]        # a 35mm-shaped size
      file_size_mb: 18
    scanner: noritsu-hs-1800      # id in data/equipment.yaml
    price: 18                     # shorthand: one price, all frame sizes
    add_ons:
      - { label: TIFF instead of JPEG, price: 5 }

  - label: Large
    formats: ["120"]
    processes: [c41]
    includes_dev: true
    billing: per_roll
    file_type: tiff
    bit_depth: 16                 # bits per channel: 8 | 16
    scanner: noritsu-hs-1800
    variants:                     # full form: price differs by frame size
      - frame_sizes: ["645", 6x6]
        resolution: { pixels: [4000, 4000] }
        price:
          - { amount: 30, date: 2026-12-05,
              source: { type: website, url: https://example.com/film } }
          - { amount: 26, date: 2024-10-20,
              source: { type: snapshot, ref: notion-labs-2024 } }
      - frame_sizes: [6x7, 6x9]
        resolution: { pixels: [5000, 4000] }
        price: 34

  - label: Process + small scan   # bundle priced by format and process
    formats: [35mm, "120"]
    processes: [c41, bw]
    includes_dev: true
    billing: per_roll
    file_type: jpeg
    resolution: { short_side_px: 2000 }  # same for every frame size
    variants:                     # one option, several prices
      - { formats: [35mm], processes: [c41], price: 19 }
      - { formats: [35mm], processes: [bw],  price: 22 }
      - { formats: ["120"],                  price: 16 }  # all processes

specialty_scans:
  - type: drum                    # drum | virtual-drum | flatbed | camera
                                  #   | rental | other
    label: Drum scan
    scanner: howtek-4500
    billing: per_frame            # per_frame | per_hour | quote
    variants:
      - formats: [35mm]
        price: 50
        output: up to 8000 dpi    # free text: labs quote this differently
      - formats: ["120", 4x5]
        quote_required: true
    notes: Wet mount extra.

sheet_film:
  develops: [bw, c41]             # [] = no; field omitted = unknown
  sizes: [4x5, 8x10]
  price_per_sheet: 6
  notes: Drop off by Tuesday for Thursday pickup.

processing_equipment: [refrema-dip-dunk]
```

### 6.2 Field rules

- **Formats** are always strings (`"120"`, not `120`). Roll film formats:
  `35mm`, `"120"`. Sheet and specialty formats add `4x5`, `5x7`, `8x10`.
- **Frame sizes** (120 only): `"645"`, `6x6`, `6x7`, `6x8`, `6x9`, `6x12`,
  `6x17`, or the values `all` / `unknown`. Always strings.
- **Prices** are in the city's currency (`city.yaml`), as charged at the
  counter (`notes` says when tax is included).
- **Price kind:** each reading is `kind: exact` (default) or `kind: from`
  when the lab only publishes a minimum ("from $8"). Totals that include a
  `from` price are shown as "from".
- **Minimum charge:** `minimum_charge` is a per-order minimum (e.g. "$20
  minimum scan price"); shown on the lab page and as a note on job totals
  below it.
- **Phone:** stored in international format (E.164), validated with
  `phone_region` from `city.yaml`; displayed in local format.
- **Hours:** OpenStreetMap `opening_hours` syntax, one string per location,
  with its own `hours_verified` date because hours change more often than
  prices.
- **Shorthand:** `price: 18` means one price reading dated and sourced by
  `prices_as_of`. `price` directly on a scan option means one variant with
  `frame_sizes: all`. The validator expands shorthand before anything else
  uses the data.
- **Variant keys:** a scan variant may narrow any of `formats`,
  `processes` and `frame_sizes`; a key left out means "all of the
  option's values" (`frame_sizes` defaults to `all`). Each value must be
  one the option itself lists. Every format × process × frame size the
  option covers must match **exactly one** variant. A variant may also
  have its own `resolution` when the size differs by format or frame
  size; it replaces the option's `resolution` for that variant.
- **Price readings** are listed newest first. The newest is the current
  price; the newest date across a lab is its "last verified" date.
- **`resolution`** (required on every roll scan, on the option or on every
  variant) records the size **exactly as the lab publishes it, in the
  lab's own units**; never convert it by hand (`derive` does, 6.5.2). It
  holds one or more of:
  - `pixels: [w, h]` · `megapixels` · `short_side_px` · `long_side_px` ·
    `dpi` · `file_size_mb`;
  - or `not_published: <what the lab does say>` (e.g. `"tier name only:
    High"`, `"'4K', no dimensions"`) when the lab gives no measurable
    size. "2K/4K" names alone are not a measure: they go here, with any
    real dimensions the lab gives elsewhere recorded as well.
  - optional `source` (6.3) when the size comes from somewhere other than
    the option's price source, e.g. a contributor's sample file.
- **Bit depth** is stored **per channel**: `bit_depth: 8 | 16`. Labs
  saying "24-bit" mean 8; "48-bit" means 16. Keep the lab's wording in
  the label. Omit it when the lab doesn't say (6.5.2 infers it).
- **`file_type`** (`jpeg | tiff | raw`) is recorded whenever the lab says
  it; it drives depth and decides whether file size can be used.

### 6.3 Sources (provenance)

Every price reading has a source:

| `type` | Extra fields | Can be re-checked automatically? |
|---|---|---|
| `website` | `url` | Yes |
| `price_list` / `receipt` | `submission` (photo kept in Tally) | No |
| `in_person` / `phone` | `submission` | No |
| `lab_staff` | `submission` | No (light check) |
| `snapshot` | `ref` (snapshot file name) | No |
| `sample_file` | `submission` (file or its details kept in Tally) | No. For `resolution` only: a contributor's delivered scan from this option; pixels, file type and bit depth read from the file. Counts as exact. |

**No personal data in the repo.** Emails, photos and sample files stay in
Tally. Lab files only hold the source type, URL and Tally submission ID,
plus the pixel dimensions, file type and bit depth read from a sample
file (never its metadata otherwise).

### 6.4 Equipment file

```yaml
# data/equipment.yaml
- id: noritsu-hs-1800
  name: Noritsu HS-1800
  kind: scanner                    # scanner | processor
  category: minilab                # minilab | virtual-drum | drum
                                   #   | flatbed | camera | dip-dunk
                                   #   | roller-transport | rotary
  description: Short plain-language explanation for the equipment page.
```

### 6.5 Calculated values (never stored)

| Value | Rule |
|---|---|
| Megapixels | Per frame, for the chosen format and frame size, from `resolution` by the rules in 6.5.2, with a confidence (exact · converted · estimated · range · unknown). |
| Size class | From megapixels and film format (table below); for a range, the lower reading decides. No size = no class. |
| File depth | 8-bit JPEG · 8-bit TIFF · 16-bit TIFF · raw · TIFF depth unknown (6.5.2). |
| Price per megapixel | Current price ÷ megapixels (lower reading). None when the size is unknown. Replaces price per MB. |
| Standard quote | See 6.5.1. The only input to the finder, the price grid and the compare page. |
| Cheapest roll scan | The standard quote with the lowest **total** for the chosen format, process and frame size. Per-frame options excluded. |
| Best roll scan | The standard quote with the highest size class (lower reading), then the larger megapixels, then the higher depth level; lowest total breaks ties. Options with no size information are never "best" if a sized option exists. |
| Job total | Developing + scan, unless `includes_dev: true`. Marked when `includes_dev: unknown`. |
| Implied scan price | For a bundle: bundle price − the lab's own developing price for the same format and process. Shown only as "implied"; none if the lab has no separate developing price. |
| Last verified | Newest price reading date in the lab file. |
| Price change | Newest vs previous reading, per price. |

**Size classes** (megapixels):

| Class | 35mm | 120 | Typical example |
|---|---|---|---|
| S | < 4 | < 8 | Frontier/Noritsu basic scan |
| M | 4–12 | 8–25 | Frontier/Noritsu "large" scan |
| L | 12–30 | 25–60 | Noritsu HS-1800 full resolution |
| XL | ≥ 30 | ≥ 60 | Imacon or drum scan |

#### 6.5.1 Standard quotes

A standard quote prices one **job** at one lab the same way for every
lab, whatever shape the lab's menu has.

- **Job:** format × process × frame size (120 only) × scan level, where
  scan level is *dev only*, a size class (S / M / L / XL) or *unknown
  size*.
- **Purchase paths:** for each roll-scan option (per roll) that covers the
  job, the total is:
  - *bundle* (`includes_dev: true`): the option's price;
  - *separate* (`includes_dev: false`): the lab's developing price + the
    option's price (no quote if the lab has no developing price for it);
  - *unknown* (`includes_dev: unknown`): developing + option price,
    marked "may exclude developing".
- **The quote** for a job cell is the path with the lowest total among the
  options at that scan level. It records: total, dev part, scan part
  (published or implied), path (bundle / separate / unknown), option
  label, megapixels (or range) with confidence and the rule used
  (6.5.2), size class, depth level, file type, scanner, turnaround,
  price kind (`exact` / `from`) and last-verified date.
- **Bundle vs separate:** when both paths exist for the same scan at one
  lab, the quote uses the cheaper one and keeps the other's total so the
  lab page can say which is cheaper (2.2).
- **Never stored:** quotes are calculated by `derive` in both Python
  (exports, tests) and the site, from the same rules; the Python version
  is the reference and the site's tests check against its output.

#### 6.5.2 Scan size and depth

Labs publish size in different units, and some mix size with depth
(file size depends on both). We convert everything to **megapixels per
frame** for size and a **depth level** for quality, and keep them
separate. Both are calculated by `derive` (Python is the reference; the
site and the scan guide use the same rules).

**Frame geometry** (nominal image area, mm; short side × long side):

| Frame | mm | Frame | mm |
|---|---|---|---|
| 35mm | 24 × 36 | 6x8 | 56 × 76 |
| 645 | 41.5 × 56 | 6x9 | 56 × 84 |
| 6x6 | 56 × 56 | 6x12 | 56 × 112 |
| 6x7 | 56 × 69.5 | 6x17 | 56 × 168 |

**Size rules**, first match wins, for one format and frame size:

- **S1 Pixels or megapixels** for a frame of this shape (aspect within
  ±5%): exact. A bare `megapixels` value is read as 35mm-shaped (3:2) on
  an option that includes 35mm.
- **S2 Short side px:** long side = short side × the frame's aspect;
  converted. Applies to every frame size.
- **S3 DPI:** each side = DPI × mm ÷ 25.4; converted. Applies to every
  frame size. (35mm at 2400 DPI = 3402 × 2268 = 7.7 MP.)
- **S4 Pixels or megapixels for a different frame shape** (typically a
  35mm size on an option that also covers 120): keep the published
  **short side** and apply this frame's aspect; **estimated (≈)**. The
  short side is the side all 120 frames share (the 6 cm side), and it
  gives the smallest of the plausible readings, so it never overstates.
  Same-shape frames (6x9 from a 35mm size) fall under S1 instead. Example:
  4492 × 6774 published → 6x6 ≈ 4492 × 4492 = 20 MP (≈M); 6x9 = 30 MP
  (exact, L).
- **S5 Long side px only:** short side = long side ÷ the frame's aspect;
  converted for the shape the lab describes, else estimated as S4.
- **S6 File size, uncompressed TIFF** (6.5.2 D-rules decide depth):
  megapixels = MB ÷ bytes per pixel (3 for 8-bit, 6 for 16-bit; MB =
  10⁶ bytes). Depth known: estimated. Depth unknown: **range** of both
  readings (MB ÷ 6 to MB ÷ 3); the lower reading decides class, filters
  and "best". (48 MB TIFF → 8–16 MP, shown "M–L · 8- or 16-bit" for
  35mm.)
- **S7 File size, JPEG or raw:** never sets size (JPEG compression varies
  roughly 5–15×; raw size varies by camera). Shown for information only.
- **S8 Nothing measurable** (`not_published`): unknown.

A file size published for the whole roll or not per frame is recorded in
the label and notes only, never in `file_size_mb`.

**Depth rules**, first match wins:

- **D1** `file_type: jpeg` → 8-bit JPEG (the baseline JPEG files labs
  deliver are 8 bits per channel).
- **D2** `bit_depth` stated → that depth.
- **D3** TIFF with pixels (or exact MP) **and** file size → bytes per
  pixel = MB ÷ MP: 2.55–3.45 → 8-bit; 5.1–6.9 → 16-bit (±15% covers MB vs
  MiB and file headers). Outside both: no depth, plus a warning (likely
  a compressed TIFF or a data error).
- **D4** `raw` → raw (16-bit class).
- **D5** TIFF otherwise → "TIFF, depth unknown".
- No `file_type` → depth unknown.

**Depth levels** for display and the depth filter, lowest to highest:
8-bit JPEG · 8-bit TIFF · 16-bit TIFF / raw. "TIFF, depth unknown" is
treated as 8-bit TIFF for filters (lower reading).

**Settling a range:** a stated `bit_depth`, pixels (D3) or a
`sample_file` source replaces the range. A sourced scanner maximum
output per format could rule out the higher reading later (needs a
sourced field in `equipment.yaml`; not part of Phase 2c).

**Never** combine size and depth into one score: a bigger 8-bit scan
prints larger and looks as good on screen; a 16-bit scan holds up better
to heavy editing. Users choose with the depth filter.

### 6.6 Modelling a lab's menu

Rules for whoever writes a lab file (people, migration, the Phase 3 AI
draft), so every lab is stored in the same shape:

1. **Record what the lab sells, as it sells it.** A bundle is one option
   with `includes_dev: true`; a scan sold on its own is `includes_dev:
   false`. Don't split a bundle into dev + scan in the file, and don't
   combine separate prices into a bundle; the site does that (6.5.1).
2. **One product = one option.** If the lab lists the same scan at
   different prices for 35mm and 120, or for C-41 and B&W, that's one
   option with variants (6.2), not two options with the same label.
3. **Developing is always under `developing`**, even when the lab only
   mentions it inside a bundle price list, if a separate develop-only
   price is published.
4. **Use the lab's own label**, made unique within the lab; put the file
   size in the label only if the lab does.
5. **Size goes in `resolution`, in the lab's own units** (6.2), never
   only in the label and never converted by hand. If the lab gives no
   measurable size, say what it does give in `not_published`. Record
   `file_type` and `bit_depth` (per channel) whenever the lab states
   them. A size given for 35mm stays a 35mm size; don't work out a 120
   size yourself (6.5.2 S4 does).
6. **Per-frame and specialty scans** go in `specialty_scans`, never in
   `roll_scans`.

Worked example: CRC lists "Process + low-res scan" at $18.90 (35mm) and
$15.75 (120), and "Scan only, low-res" at $10. That is two options: the
bundle (one option, two format variants) and the scan-only option. With
developing at $8.50, the 35mm C-41 low-res quote is the separate path,
$18.50, with a note that the bundle is $0.40 more.

---

## 7. Validation

One Pydantic schema in `src/filmlabs/schema.py` is the only definition of
the data. From it we generate JSON Schema (editor autocomplete and inline
errors) and TypeScript types (the site). Data is loaded strictly: no silent
type conversion.

### 7.1 Errors (block the merge)

- Wrong types, unknown fields, values outside allowed lists.
- Prices ≤ 0; dates in the future; invalid URLs.
- `scanner` / equipment ids that don't exist in `equipment.yaml`.
- File name doesn't match the lab's slug; duplicate slugs or names.
- Price readings not newest-first, or two readings with the same date.
- Coordinates outside `bounds`, or `area` not in `areas` (`city.yaml`).
- Phone not a valid number for the region; `hours` not valid
  `opening_hours` syntax.
- Shorthand price used without `prices_as_of`.
- A frame size listed in two variants of the same scan option; more
  generally, a format × process × frame size matched by more than one
  variant, or by none (6.2).
- A variant `formats` / `processes` value the option itself doesn't list.
- Two roll-scan options in one lab with the same label (6.6 rule 2).
- A roll scan with no `resolution` (on the option or on every variant).
- A label that contains a size (px, MP, MB, DPI, "2K/4K") while
  `resolution` has no measure and no `not_published` mentioning it
  (6.6 rule 5).
- `bit_depth` other than 8 or 16; `bit_depth: 16` on a JPEG.

### 7.2 Warnings (shown in the pull request, don't block)

- Price changed by more than 30% from the previous reading.
- A higher size class costs less than a lower one at the same lab.
- `includes_dev: unknown`.
- `resolution: not_published` (listed in the audit, 6.5.2 S8).
- TIFF with pixels and file size whose bytes per pixel fit neither 8-
  nor 16-bit (6.5.2 D3).
- Options at one lab with the same pixel dimensions but different size
  classes for the same format and frame size.
- A `sample_file` size differs by more than 10% from the lab's
  published size for the same option.
- Two roll-scan options in one lab with the same `includes_dev`, file size
  and pixels that cover the same format and process (probably one product
  split in two, 6.6 rule 2).
- A bundle (`includes_dev: true`) for a format and process the lab has no
  developing entry for, while it has developing entries for other
  formats or processes (6.6 rule 3).
- Website-sourced price older than 12 months.
- `hours_verified` older than 6 months.
- A current price is `kind: from` (exact price unknown).
- Website points to Yelp or Instagram instead of the lab's own site.

### 7.3 Where checks run

- GitHub Actions on every pull request, set as a **required check** with
  branch protection on `main`.
- Locally before commit (pre-commit hook running `uv run filmlabs validate`).
- Inside submission processing, before a pull request is opened.

---

## 8. Contributions

### 8.1 Tally form

| Field | Required | Notes |
|---|---|---|
| New lab or update? | Yes | Updates choose from the current lab list |
| What changed / what they offer | Yes | Free text, plus optional quick fields: service, price, per roll or per frame, includes developing?, file size |
| Where did this come from? | Yes | Lab website (URL required) · price list or receipt (photo upload) · in person · phone · I work at / own this lab |
| Quick "contact info / hours changed" option | No | Skips the price questions |
| Sample scan ("I have files from this lab") | No | Which scan option, then either upload one delivered scan file or type its pixel dimensions, file type and bit depth (from the file's info). For a large TIFF, typing is offered first because of upload limits. Only the dimensions, file type and depth reach the repo (6.3 `sample_file`). |
| Date seen | Yes | Defaults to today |
| Email | Conditional | Required when the source can't be checked (in person, phone, no URL or photo); otherwise optional |

### 8.2 Processing submissions

```text
Tally ─► collect ─► 1. draft YAML change ─► 2. validate + flag ─► 3. pull request
                    (AI model)              (plain code)          (you review, merge)
```

1. **Collect:** a scheduled GitHub Action pulls new submissions from the
   Tally API (or a Tally webhook, if it can authenticate to GitHub; to verify
   at build time).
2. **Draft:** an AI model turns the free text into a proposed YAML change,
   following the modelling rules in 6.6 (given to it in full).
   This is the only AI step; it never decides whether data is correct.
3. **Validate and flag:** the section 7 checks, plus:
   - source URL broken or doesn't mention a price;
   - new lab address can't be geocoded, or may duplicate an existing lab;
   - source is `lab_staff`;
   - a sample file whose size differs from the lab's published size
     (7.2), or whose option can't be matched to one in the lab file;
   - per roll / per frame or `includes_dev` unclear.
4. **Pull request:** one per submission, with the Tally submission ID and
   the list of flags. Flagged pull requests get a `needs-follow-up` label and
   a note to contact the submitter through Tally. No email in the pull
   request.
5. **Review:** you merge, edit or close. Merging deploys the site.

### 8.3 Stale-price check

A monthly GitHub Action re-fetches website-sourced URLs and opens an issue
listing labs whose prices are more than 12 months old or whose page changed.

It reports three outcomes separately, because they mean different things:

- **changed:** page loads and differs from last time; check prices.
- **unreachable:** blocked (403), certificate error, timeout. Common for
  Yelp and Instagram; a certificate error on the lab's own site may mean it
  closed. Check by hand.
- **moved:** redirects to another domain (Contact Photo already does). The
  lab may have rebranded or merged.

---

## 9. Build order

Each phase ends with something working and checked before the next begins.

### Phase 0: setup

- `git init`, GitHub repository `filmlabs`, MIT `LICENSE`, branch
  protection on `main`.
- Server: web server, deploy user and key, DNS for the domain.
- `uv` Python project and Astro project skeletons; Ruff, pytest, type
  checker.
- **Done when:** an empty validation and an empty site both run in GitHub
  Actions, and a merge to `main` deploys a placeholder page over HTTPS.

### Phase 1: data foundation

- Pydantic schema, shorthand expansion, calculated values, validator.
- Tests: valid and invalid fixture files; the Notion resolution tables as
  calculator test cases.
- `city.yaml` for NYC, and `examples/example-city/` that validates.
- Migration script: Notion (with your 2026 updates) → `data/labs/*.yaml`,
  with `notion-labs-2024.yaml` added as the older price reading, following
  the dating rule in 11.1.
- Manual review of every migrated lab, using the checklist in 11.2: real
  scan options from the lab's site instead of Low/Med/High, `includes_dev`,
  per-frame options moved to specialty scans, notes split into fields,
  contact info and hours.
- Geocode each location once; store coordinates.
- `equipment.yaml` from the Notion Equipment database.
- **Done when:** every lab file validates, CI rejects a deliberately broken
  file, and every migrated price is traceable to Notion or the snapshot.

### Phase 2: site MVP

- Lab finder (map, list, table, job picker, filters), lab detail page,
  scan resolution guide with calculator.
- Contact-sheet design system.
- **Done when:** a user can answer "cheapest 35mm C-41 dev + scan of at least
  size class M near me" in under a minute on a phone, every number shown
  matches the YAML, and both halves of the design check in 4.6 pass.

### Phase 2b: standard comparison

Added 2026-12-08 after the MVP showed labs priced in different shapes
(bundles vs separate prices, one product repeated per format) that
couldn't be compared directly. Comes before Phase 3 so contributions
arrive in the standard shape.

1. **Plan:** this section, 2.1–2.4, 6.2, 6.5.1, 6.6 and the 7.x checks
   (done first).
2. **Quotes and job matching:** standard quotes (6.5.1) in Python
   `derive.py` and site `derive.ts`; `matchJob` uses them, so "cheapest"
   compares totals and "best" compares size class. Fixes the MVP bug
   where scan options were ranked by their own price before developing
   was added, and "best" meant most expensive. CRC is a test case.
3. **Schema:** variant keys `formats` / `processes` (+ `file_size_mb`,
   `pixels` overrides); new errors and warnings (7.1, 7.2); JSON Schema
   and TS types regenerated.
4. **Data cleanup:** merge options split by format or process (CRC,
   Picture House and any others the new checks list) and apply 6.6 to
   every lab file. Each price keeps its readings and sources.
5. **Site:** "dev + scan = total" breakdown everywhere (2.2); lab page
   standard price grid and "As listed by the lab" (2.4, 4.4).

- **Done when:** for every lab and every job, the finder total equals the
  standard quote from Python (checked by a test over all lab files);
  "best" never picks a lower size class than another option the lab
  offers for the job; no lab has two roll-scan options with the same
  label; every lab page shows the grid; and the design check in 4.6
  passes for the changed lab page.

### Phase 2c: scan size and depth

Added 2026-12-09 after a sweep of all 112 per-roll scan options found
49 (44%) with no size class: 20 had the size only in the label (Full
Spectrum, Nice Film Club, Pro Image, Gowanus, one Bleecker option),
29 had no size at all (mostly Notion's Low/Medium/High tiers). Some
classed options were wrong because the class came from JPEG file size
before pixels: West Lab's three 3024 × 2005 px options (6.1 MP, M) were
classed S, and Pink Folder's 30 MP high JPEG M instead of XL.

1. **Code:** `resolution` and per-channel `bit_depth` in the schema
   (6.2); size and depth rules (6.5.2) in Python `derive.py` and site
   `derive.ts`; standard quotes, "best", filters and the price grid use
   them; price per megapixel replaces price per MB; new errors and
   warnings (7.1, 7.2); `sample_file` source type (6.3); JSON Schema and
   TS types regenerated. Test cases: every worked example in 6.5.2,
   West Lab, Pink Folder (D3 gives 8-bit at ~90 MB and 16-bit at
   ~180 MB), Nice Film Club 120 (S4).
2. **Audit command:** `uv run filmlabs audit` prints, per lab and
   option, the class per format, megapixels, confidence, rule used,
   depth and flags, plus coverage (share of option × format with a
   class, split by confidence). CI posts the summary on every pull
   request that touches `data/`.
3. **Data migration:** move existing `pixels` / `file_size_mb` into
   `resolution`; convert `bit_depth` 24 → 8 and 48 → 16. Mechanical; the
   audit before and after shows only the changes the new rules explain.
4. **Data sweep:** record every size that is only in a label; re-check
   each lab's website for the 29 with no size (6.6 rule 5); anything
   still missing gets `not_published` with what the lab does say. Every
   price keeps its readings and sources.

- **Done when:** every roll scan has `resolution`; no label holds a size
  that isn't recorded; no JPEG or raw file size decides a class; the
  Python and site size, depth and quote outputs match for every lab
  (test over all lab files); the audit runs in CI; and every option is
  either classed or `not_published` with a reason.

### Phase 2d: scan guide

Makes the scan guide a main resource and shows the site's value (2.3).
Depends on 2c.

1. **Guide:** hub `/guides/scans` and the five question pages (2.3);
   `/guides/scan-resolution` redirects to the hub; nav label
   "Understanding scans".
2. **Calculator:** every published unit as input, confidence and depth
   as output, "What depth is this TIFF?" mode; same `derive` functions as
   the site.
3. **Translation table** and lab examples generated from the data.
4. **On the site:** size markers with their conversion and guide links
   (2.2); "The lab calls it / We measure it" on the lab page grid (2.4);
   the generated line under the finder title (2.3).

- **Done when:** a test checks that every number on the guide pages
  equals `derive`'s output; every technical claim on the guide is
  sourced or shown as a worked calculation; every size class shown on
  the site links to the guide; the old guide URL redirects; and the
  design check in 4.6 passes for the hub and one question page.

### Phase 3: contributions

- Tally form, submission processing, flags, pull requests; `/contribute`
  and `/about`.
- **Done when:** a test submission of each source type produces a correct,
  correctly flagged pull request, and no personal data reaches the repo.

### Phase 4: extras

- Compare labs page (2.5), built on standard quotes.
- Equipment page, price change notes on lab pages, city price index chart,
  stale-price check, SQLite download.

---

## 10. Open questions

1. **Domain — decided 2026-12-07: `filmlabsnyc.com`.** Cheaper than
   `filmlabs.nyc`, no NYC nexus attestation, and the name generalises to
   other cities' forks (`filmlabs<city>.com`). If `filmlabs.nyc` is bought
   later, redirect it here.
2. **AI model and cost** for the drafting step: decide in Phase 3.
3. **Server details — decided 2026-12-07:** existing Vultr machine with
   CyberPanel (OpenLiteSpeed); deploy via the site's CyberPanel user and a
   dedicated SSH key. DNS provider: wherever `filmlabsnyc.com` is registered.

---

## 11. Data notes from the Notion migration

Found while reading the Notion data and from a 2026 price-check pass
against lab websites; to resolve in Phase 1.

### 11.1 Dating rule for migrated prices

Notion only records when a *row* was last edited, not which fields were
checked, so a partly updated row would make unchecked prices look current.
The migration therefore compares each value with the 2024 snapshot:

- **Changed since the snapshot:** new reading dated when it was changed,
  source = the lab page it was checked against.
- **Unchanged and confirmed** (listed as confirmed in 11.2): new reading
  with today's date and the source page.
- **Unchanged and not confirmed:** keeps only the 2024 reading. The lab
  shows its true "last verified" age instead of a false new date.
- **Assumed values** (e.g. one published price applied to both C-41 and
  B&W) get a note saying so and a validation warning until confirmed.

### 11.2 Per-lab checklist (as of 2026-12-05)

Most labs publish more scan options than Notion's Low/Med/High (Picture
House 10/20/30/40/50 MB, Bleecker JPEG/25/45–48/55/80 MB, LTI 18/24/48/80
MB). This confirms the plan to store real options: migrate each lab's
options from its site, not from the three Notion columns.

| Lab | Status | To do |
|---|---|---|
| Exposure Therapy | ✅ Updated in Notion (all 16 prices: dev 7.99, scans 10.99 / 15.99 / 20.99) | Nothing |
| Accurate Photo | Developing updated (C-41 7.99 / 8.99, B&W 8.99 / 9.99 for 35mm / 120) | Scans: site standard JPEG 14.99 / 19.99 / 15.99 / 20.99 vs Notion Low 13.99 / 18.99 / 14.99 / 19.99; 35mm Med (22.99 / 23.99) has no match on the site |
| Picture House | Developing updated (C-41 10, B&W 16) | All scans: map the site's 5 MB tiers |
| LTI Lightside | Developing set to 9 for C-41 and B&W | **Assumption:** the site lists one "Film Processing Only" price. Confirm it covers B&W. Scans: site tiers 18 / 24 / 48 / 80 MB |
| Pro Image | Developing confirmed (C-41 8.95, B&W 9.95) | Scans: site Standard TIFF $16, hi-res $29, pro $40 vs Notion 15.95 / 27.95 / 37.95; site contradicts itself ("$20 minimum scan price" vs $8 standard JPEG) → likely `minimum_charge` |
| Photodom | Not updated | Developing: site "from $8" vs Notion 6 → `kind: from`. Scans: site "from $6" (Noritsu), "from $9" (Frontier) vs Notion 12 / 17 / 20 |
| Bleecker Digital | Not updated | Scans: map JPEG / 25 / 45–48 / 55 / 80 MB options |
| Kubus Photo | Not updated | Developing: site 35mm $8.50, 120 $7.00 vs Notion. **Unsure the page matched the right lab.** Check by hand |
| CRC | Not updated | 35mm B&W Low/High blank; site 35mm low-res bundle $18.90; map Med/High |
| Contact Photo | Not updated | Low: site "from $17.25" (dev + scan) vs 16.25; developing "from $7.00" vs 8.25. **Site redirects to thefilmlabnyc.com:** check for rebrand or merger |
| Griffin Editions | Not updated | Site lists no C-41 or scan prices. Check by hand. (Notion spells it "Grifin": fix) |
| Sammy Photo Lab | Not checkable (Yelp 403) | 35mm High = $5 is the per-frame 40 MB scan → specialty scan. Check by hand |
| B&H | Not checkable (403) | Check by hand |
| Eliz Digital | Not checkable (Yelp 403) | Check by hand |
| Photo Life | Not checkable (Instagram) | Check by hand |
| Luster | Not checkable (certificate error) | Check by hand; confirm still open |
| The Color House | Not checkable (certificate error) | Check by hand; confirm still open |
| NYC Film Lab | No prices on services page | Check by hand |
| Nice | No prices on homepage | Check by hand |
| 5R Photo Lab | Prices didn't load | Check by hand |
| Quick Color Photo | No film prices on site | Notion C-41 Low 18 unconfirmed |
| NYC Photo Lab, PhotoReal | No website in Notion | Find a site or drop |
| Duggal | No film services listed | Probably drop |

### 11.3 Other notes

- Empty or nearly empty rows: NYC Photo Lab, PhotoReal ("sends out scans"),
  Duggal (no prices).
- Sammy's "High" scan is per frame (40 MB): moves to specialty scans.
- Pro Image has two locations.
- Some websites point to Yelp or Instagram (Sammy's, Eliz Digital, Photo
  Life).
- Notes that become structured fields: delivery fees (Sammy's, Bleecker,
  Kubus), TIFF upgrade (B&H), drum scans (The Color House, Luster), Imacon
  (CRC), scanner rental (Contact Photo), raw scans (NYC Film Lab), custom
  scanning (Nice), discounts (Picture House, Kubus, Nice).
- "Scan price includes dev?" is unclear for Sammy's and Picture House.
- The untitled "New database" in Notion is empty; the resolution guide
  replaces it.
