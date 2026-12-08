"""Migrate the 2024 Notion snapshot into data/labs/*.yaml (plan Phase 1).

Dating rule (plan 11.1): Notion records when a *row* was last edited, not
which fields were checked. Each value is therefore compared with the
2024 snapshot:

- confirmed with a 2026 reading (plan 11.2): new reading dated
  2026-12-05 (the price-check pass), source = the lab's website, on top
  of the 2024 snapshot reading;
- unchanged and confirmed: same, with the confirmed value;
- unchanged and not confirmed: keeps only the 2024 reading, dated by the
  row's last_updated, so the lab shows its true "last verified" age.

Structural moves attested in the snapshot notes (per-frame scans to
specialty scans, add-ons, delivery methods) are applied here; everything
else stays for the manual per-lab review (plan 11.2), whose remaining
work is written to docs/migration-review.md.

Run: uv run python scripts/migrate_notion.py
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path

import yaml

from filmlabs.schema import slugify

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "data/snapshots/notion-labs-2024.yaml"
LABS_DIR = ROOT / "data/labs"
REVIEW_DOC = ROOT / "docs/migration-review.md"
EQUIPMENT_IDS_DOC = ROOT / "scripts/notion-equipment-ids.txt"

CHECK_DATE = date(2026, 12, 5)  # the 2026 price-check pass (plan 11.2)
SNAPSHOT_REF = "notion-labs-2024"

DROPPED = {"Duggal", "NYC Photo Lab", "PhotoReal"}  # plan 11.2/11.3
NAME_FIXES = {
    "Grifin Editions": "Griffin Editions",  # plan 11.2
    "Nice": "Nice Film Club",  # the lab's own brand name
    # Rebranded: the lab is the film-lab arm of NYC Street Photography
    # Collective D.B.A. Contact Photo (confirmed on thefilmlabnyc.com).
    "Contact Photo": "The Film Lab by Contact Photo",
}

# Labs whose file is now hand-maintained after the per-lab review
# (plan 11.2); migration leaves them alone. Key: snapshot lab name.
# Value: review date, shown in docs/migration-review.md.
REVIEWED: dict[str, date] = {
    "Luster": date(2026, 12, 8),
    "The Color House": date(2026, 12, 8),
    "Contact Photo": date(2026, 12, 8),
    "Photodom": date(2026, 12, 8),
    "Kubus Photo": date(2026, 12, 8),
    "CRC": date(2026, 12, 8),
    # Triaged 2026-12-08 (problematic-sites pass): contact info recorded,
    # prices still need manual verification.
    "5R Photo Lab": date(2026, 12, 8),
    "B&H": date(2026, 12, 8),
    "Photo Life": date(2026, 12, 8),
    "Sammy Photo Lab": date(2026, 12, 8),
    "Eliz Digital": date(2026, 12, 8),
    # Batch 2 (2026-12-08): full reviews against each lab's site.
    "Bleecker Digital": date(2026, 12, 8),
    "LTI Lightside": date(2026, 12, 8),
    "Picture House + thesmalldarkroom": date(2026, 12, 8),
    "Accurate Photo": date(2026, 12, 8),
    "Pro Image": date(2026, 12, 8),
    "Nice": date(2026, 12, 8),
    "NYC Film Lab": date(2026, 12, 8),
    "Griffin Editions": date(2026, 12, 8),
    "Exposure Therapy": date(2026, 12, 8),
}

DELIVERY_MAP = {"USB": "usb", "E-mail": "email", "CD": "cd", "Website": "download"}

# Notion Equipment database page ids -> data/equipment.yaml ids (resolved
# from Notion; see scripts/notion-equipment-ids.txt for the full record).
PROC_EQUIPMENT_MAP = {
    "6b29ea60d87c41d4b68297b413d5773c": "refrema-dip-dunk",
    "e44b4e52cd1b46bbb163586e9a5e0ec6": "agfa-dlab-1",
    "5e55458ee83c4d8e81c263598bbf8181": "agfa-fp-1-44",
    "582c395acca644d8a5280fe5cbcb14c7": "noritsu-v30",
    "46b855a84ac64fabb0a229c98403cbf7": "noritsu-v30-bw",
    "a061996183ca40769127cc6fe634eee3": "manual-bw",
    "12932c97805e80c19730d3b65855996b": "noritsu-v50",
}
SCANNER_MAP = {
    "7fd12895b7e84f08a4f5db2df01047ed": "noritsu-hs-1800",
    "ba2c829c7083449da1f960003b2d2883": "noritsu-ls-600",
    "89a3415347404ce9a425ddace07a448b": "durst-sigma",
    "5d77d2a519b14a159194508aee333717": "fuji-frontier",
    "3141f5da0442452c95e29677527f8f7e": "imacon-949",
    "d61db1f5941d4579bd3c9495e69927fd": "noritsu-ls-1100",
    "12d32c97805e80dcbdbbeb8269d87837": "kodak-hr-500",
    "a18281ad00724bfbbc5ed07a9ea0ec4d": "drum-scanner",
    "a2b507bfb5194eaba40b8067a57051ce": "dslr",
    "0476419c64aa4a91bffe4eeab6b43114": "epson-v600",
    "b1a00ea54e9a4d2d833245feabe24185": "epson-v850",
    "12932c97805e8029b02be706d2bf74d3": "epson-v700",
    "12d32c97805e8077931cefc11afe06e1": "epson-10000xl",
    "12d32c97805e8084ae2ecec240c8a363": "creo-eversmart-supreme",
}

# Confirmed 2026 values from plan 11.2. Dev: (format, process) -> amount.
# Scans: (format, process) -> {tier: amount}; tiers absent there keep
# only their 2024 reading.
CONFIRMED: dict[str, dict[str, object]] = {
    "Exposure Therapy": {
        "status": "open",
        "dev": {
            ("35mm", "c41"): 7.99,
            ("35mm", "bw"): 7.99,
            ("120", "c41"): 7.99,
            ("120", "bw"): 7.99,
        },
        "scans": {
            ("35mm", "c41"): {"low": 10.99, "medium": 15.99, "high": 20.99},
            ("35mm", "bw"): {"low": 10.99, "medium": 15.99, "high": 20.99},
            ("120", "c41"): {"low": 10.99, "medium": 15.99, "high": 20.99},
            ("120", "bw"): {"low": 10.99, "medium": 15.99, "high": 20.99},
        },
    },
    "Accurate Photo": {
        "status": "open",
        "dev": {
            ("35mm", "c41"): 7.99,
            ("35mm", "bw"): 8.99,
            ("120", "c41"): 8.99,
            ("120", "bw"): 9.99,
        },
        # "Standard JPEG" replaces Notion Low; 35mm Medium has no match
        # on the site, so those stay 2024-only until reviewed.
        "scans": {
            ("35mm", "c41"): {"low": 14.99},
            ("35mm", "bw"): {"low": 19.99},
            ("120", "c41"): {"low": 15.99},
            ("120", "bw"): {"low": 20.99},
        },
    },
    "Picture House + thesmalldarkroom": {
        "status": "open",
        "dev": {("35mm", "c41"): 10, ("35mm", "bw"): 16, ("120", "c41"): 10, ("120", "bw"): 16},
    },
    "LTI Lightside": {
        "status": "open",
        # Assumption (plan 11.2): the site lists one "Film Processing
        # Only" price; confirmed for C-41, applied to B&W until checked.
        "dev": {("35mm", "c41"): 9, ("35mm", "bw"): 9, ("120", "c41"): 9, ("120", "bw"): 9},
    },
    "Pro Image": {
        "status": "open",
        # Developing confirmed unchanged (plan 11.2): new reading dated
        # with the check pass, on top of the 2024 reading.
        "dev": {
            ("35mm", "c41"): 8.95,
            ("35mm", "bw"): 9.95,
            ("120", "c41"): 8.95,
            ("120", "bw"): 9.95,
        },
        "scans": {
            ("35mm", "c41"): {"low": 16, "medium": 29, "high": 40},
            ("35mm", "bw"): {"low": 16, "medium": 29, "high": 40},
            ("120", "c41"): {"low": 16, "medium": 29, "high": 40},
            ("120", "bw"): {"low": 16, "medium": 29, "high": 40},
        },
    },
}

# Remaining manual work per lab (plan 11.2 To-do column), reproduced in
# docs/migration-review.md. Labs absent here had nothing to do beyond
# the migration itself.
TODO = {
    "Accurate Photo": "Scans: site standard JPEG mapped to Low; 35mm Medium (22.99/23.99) "
    "has no match on the site - decide keep or drop.",
    "LTI Lightside": "Confirm the single 'Film Processing Only' price covers B&W. "
    "Scans: site tiers are 18 / 24 / 48 / 80 MB - map sizes and real labels.",
    "Pro Image": "Site contradicts itself ('$20 minimum scan price' vs $8 standard JPEG); "
    "minimum_charge set to 20 - confirm. Two locations.",
    "Photodom": "Site: developing 'from $8', scans 'from $6' (Noritsu) / 'from $9' (Frontier) "
    "vs Notion 12/17/20 - check by hand, then replace tier labels.",
    "Kubus Photo": "Site 35mm $8.50, 120 $7.00 vs Notion. Unsure the page matched the right "
    "lab - check by hand.",
    "CRC": "35mm B&W Low/High blank in Notion; site 35mm low-res bundle $18.90 - "
    "map Med/High tiers to real site options.",
    "Contact Photo": "Site redirected to thefilmlabnyc.com - check for rebrand or merger. "
    "Site: 'from $17.25' (dev + scan), developing 'from $7.00'.",
    "Griffin Editions": "Site lists no C-41 or scan prices. Check by hand.",
    "Sammy Photo Lab": "Not checkable (Yelp 403). 35mm High moved to specialty (per-frame 40 MB) - "
    "confirm. Check by hand.",
    "B&H": "Not checkable (403). Check by hand.",
    "Eliz Digital": "Not checkable (Yelp 403). Check by hand.",
    "Photo Life": "Not checkable (Instagram). Check by hand.",
    "Luster": "Not checkable (certificate error). Confirm still open; check by hand.",
    "The Color House": "Not checkable (certificate error). Confirm still open; drum-scan prices "
    "20/50/60 need mapping. Check by hand.",
    "NYC Film Lab": "No prices on services page. Check by hand.",
    "Nice": "No prices on homepage. Check by hand.",
    "5R Photo Lab": "Prices didn't load. Check by hand.",
    "Quick Color Photo": "No film prices on site; Notion C-41 Low 18 unconfirmed.",
    "Picture House + thesmalldarkroom": "Scans: map the site's 5 MB tiers; includes_dev unclear. "
    "Max 50 MB scan; -10% uncut; -20% for 7-day turnaround.",
    "Bleecker Digital": "Scans: map JPEG / 25 / 45-48 / 55 / 80 MB options from the site.",
    "Exposure Therapy": "Nothing (all 16 prices confirmed 2026-12-05).",
}

# Snapshot scan tiers, in display order.
TIERS = (
    ("low", "scan_low", "Low"),
    ("medium", "scan_medium", "Medium"),
    ("high", "scan_high", "High"),
)
FORMATS = ("35mm", "120")
PROCESSES = ("c41", "bw")


class Flow(dict):
    """Dict that dumps in YAML flow style (readings, sources)."""


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True  # no YAML aliases: every reading spelled out


_Dumper.add_representer(
    Flow,
    lambda dumper, data: dumper.represent_mapping(
        "tag:yaml.org,2002:map", data.items(), flow_style=True
    ),
)


def _dump(data: dict) -> str:
    return yaml.dump(
        data,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=100,
        default_flow_style=False,
    )


def _area_of(address: str) -> str:
    lowered = address.lower()
    for needle, area in (
        ("brooklyn", "brooklyn"),
        ("queens", "queens"),
        ("bronx", "bronx"),
        ("staten", "staten-island"),
    ):
        if needle in lowered:
            return area
    return "manhattan"


def _turnaround(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    if text in {"same day", "same-day"}:
        return "same-day"
    if text.endswith("day") or text.endswith("days"):
        return f"{text.split()[0]}d"
    raise ValueError(f"unmapped turnaround: {raw!r}")


def _old_reading(amount: float, observed: date) -> Flow:
    return Flow(amount=amount, date=observed, source=Flow(type="snapshot", ref=SNAPSHOT_REF))


def _new_reading(amount: float, url: str | None) -> Flow:
    return Flow(amount=amount, kind=None, date=CHECK_DATE, source=Flow(type="website", url=url))


def _readings(old: float | None, new: float | None, observed: date, url: str | None) -> list[Flow]:
    """Newest-first reading list per the dating rule (plan 11.1)."""
    readings: list[Flow] = []
    if new is not None:
        readings.append(_new_reading(new, url))
    if old is not None:
        readings.append(_old_reading(old, observed))
    return [Flow((k, v) for k, v in r.items() if v is not None) for r in readings]


def _dev_entries(
    prices: dict,
    confirmed: dict | None,
    observed: date,
    turnaround: str | None,
    url: str | None,
) -> list[dict]:
    entries = []
    confirmed_dev = (confirmed or {}).get("dev", {})
    for fmt in FORMATS:
        for proc in PROCESSES:
            cell = (prices.get(fmt) or {}).get(proc) or {}
            old = cell.get("dev")
            new = confirmed_dev.get((fmt, proc))
            if old is None and new is None:
                continue
            entry: dict = {
                "format": fmt,
                "process": proc,
                "price": _readings(old, new, observed, url),
            }
            if turnaround:
                entry["turnaround"] = turnaround
            entries.append(entry)
    return entries


def _scan_options(
    prices: dict,
    confirmed: dict | None,
    observed: date,
    drop_tiers: dict[str, set[str]] | None = None,
    url: str | None = None,
) -> list[dict]:
    """Group Notion tier prices into roll-scan options.

    Combos whose (new, old) values are equal merge into one option;
    differing values stay separate options so prices stay per lab tier.
    """
    drop_tiers = drop_tiers or {}
    confirmed_scans = (confirmed or {}).get("scans", {})
    options: list[dict] = []
    for tier_key, price_key, label in TIERS:
        groups: dict[tuple[float | None, float | None], dict] = {}
        for fmt in FORMATS:
            for proc in PROCESSES:
                if fmt in drop_tiers.get(tier_key, set()):
                    continue
                cell = (prices.get(fmt) or {}).get(proc) or {}
                old = cell.get(price_key)
                new = (confirmed_scans.get((fmt, proc)) or {}).get(tier_key)
                if old is None and new is None:
                    continue
                group = groups.setdefault((new, old), {"formats": [], "processes": []})
                if fmt not in group["formats"]:
                    group["formats"].append(fmt)
                if proc not in group["processes"]:
                    group["processes"].append(proc)
                group.setdefault("old", old)
                group.setdefault("new", new)
        for group in groups.values():
            options.append(
                {
                    "label": label,
                    "formats": group["formats"],
                    "processes": group["processes"],
                    "includes_dev": "unknown",
                    "billing": "per_roll",
                    "price": _readings(group["old"], group["new"], observed, url),
                }
            )
    return options


def _as_of(readings: list[Flow]) -> Flow | None:
    """prices_as_of from the lab's newest reading (for shorthand output)."""
    if not readings:
        return None
    newest = max(readings, key=lambda r: r["date"])
    return Flow(date=newest["date"], source=copy.deepcopy(newest["source"]))


def _use_shorthand(price: list[Flow], as_of: Flow | None) -> object:
    """Bare number when the single reading matches prices_as_of."""
    if as_of is None or len(price) != 1:
        return price
    reading = price[0]
    if reading["date"] == as_of["date"] and reading["source"] == as_of["source"]:
        return reading["amount"]
    return price


def _apply_shorthand(lab: dict) -> None:
    as_of = lab.get("prices_as_of")
    for entry in lab.get("developing", []):
        entry["price"] = _use_shorthand(entry["price"], as_of)
    for scan in lab.get("roll_scans", []):
        scan["price"] = _use_shorthand(scan["price"], as_of)
        for variant in scan.get("variants") or []:
            variant["price"] = _use_shorthand(variant["price"], as_of)
        for add_on in scan.get("add_ons") or []:
            add_on["price"] = _use_shorthand(add_on["price"], as_of)
    for special in lab.get("specialty_scans", []):
        for variant in special.get("variants") or []:
            if "price" in variant:
                variant["price"] = _use_shorthand(variant["price"], as_of)
    if lab.get("sheet_film") and "price_per_sheet" in lab["sheet_film"]:
        lab["sheet_film"]["price_per_sheet"] = _use_shorthand(
            lab["sheet_film"]["price_per_sheet"], as_of
        )


def _structural_options(
    name: str, observed: date, url: str | None
) -> tuple[list[dict], str | None]:
    """Specialty scans and notes additions attested in the snapshot notes."""
    specialty: list[dict] = []
    extra_note: str | None = None
    if name == "Sammy Photo Lab":
        # 35mm High is the per-frame 40 MB scan (plan 11.2/11.3): move it.
        specialty.append(
            {
                "type": "other",
                "label": "40 MB per-frame scan",
                "billing": "per_frame",
                "variants": [
                    {
                        "formats": ["35mm"],
                        "price": _readings(5, None, observed, url),
                        "output": "40 MB",
                    }
                ],
                "notes": "Notion listed the $5 per-frame 40 MB scan for C-41 and B&W alike.",
            }
        )
    elif name == "Contact Photo":
        specialty.append(
            {
                "type": "rental",
                "label": "Scanner rental",
                "billing": "per_hour",
                "variants": [{"formats": ["35mm", "120"], "quote_required": True}],
                "notes": "Scanners rentable per hour.",
            }
        )
    elif name == "The Color House":
        specialty.append(
            {
                "type": "drum",
                "label": "Drum scan",
                "billing": "per_frame",
                "variants": [{"formats": ["35mm", "120"], "quote_required": True}],
                "notes": "Notion note: drum scans available for 20/50/60 - mapping unclear.",
            }
        )
    elif name == "Luster":
        specialty.append(
            {
                "type": "drum",
                "label": "Drum scan",
                "billing": "per_frame",
                "variants": [{"formats": ["35mm", "120"], "quote_required": True}],
            }
        )
    elif name == "Nice":
        specialty.append(
            {
                "type": "other",
                "label": "Custom scanning",
                "billing": "per_frame",
                "variants": [
                    {"formats": ["35mm", "120"], "price": _readings(24.99, None, observed, url)}
                ],
            }
        )
    return specialty, extra_note


def _scan_tweaks(scan: dict, name: str) -> None:
    """Size/equipment facts attested in snapshot notes, per option label."""
    label = scan["label"]
    if name == "Exposure Therapy":
        if label == "Low":
            scan["scanner"] = "agfa-dlab-1"  # note: 'Agfa for low scans'
        elif label in {"Medium", "High"}:
            scan["file_size_mb"] = 18 if label == "Medium" else None
            scan["scanner"] = "noritsu-hs-1800"
    elif name == "Sammy Photo Lab" and label == "Medium":
        scan["file_size_mb"] = 25
    elif name == "CRC":
        if label == "Low":
            scan["file_size_mb"] = 18
            scan["scanner"] = "fuji-frontier"
        elif label == "High":
            scan["scanner"] = "imacon-949"
    elif name == "B&H":
        scan["file_type"] = "jpeg"
        if label == "Low":
            scan["add_ons"] = [
                {"label": "TIFF instead of JPEG", "price": [_old_reading(5, scan["_observed"])]}
            ]


def migrate_lab(entry: dict, coords: dict[str, tuple[float, float]] | None = None) -> dict | None:
    name = NAME_FIXES.get(entry["name"], entry["name"])
    if name in DROPPED:
        return None
    confirmed = CONFIRMED.get(name)
    observed = entry["last_updated"].date()
    addresses = entry["address"]
    if isinstance(addresses, str):
        addresses = [addresses]
    coords = coords or {}
    locations = [
        {
            "address": address,
            "area": _area_of(address),
            **({"lat": coords[address][0], "lng": coords[address][1]} if address in coords else {}),
        }
        for address in addresses
    ]

    delivery = [DELIVERY_MAP[d] for d in entry.get("scan_delivery", []) if d in DELIVERY_MAP]
    turnaround = _turnaround(entry.get("dev_turnaround"))
    prices = entry.get("prices") or {}

    # Sammy's 35mm High is per-frame: excluded from roll scans here.
    drop_tiers: dict[str, set[str]] = {}
    if name == "Sammy Photo Lab":
        drop_tiers["high"] = {"35mm"}

    website: str | None = entry.get("website") or None
    lab: dict = {
        "name": name,
        "status": (confirmed or {}).get("status", "unverified"),
        "website": website,
        "locations": locations,
    }
    if delivery:
        lab["delivery"] = delivery

    notes = (entry.get("notes") or "").strip() or None
    if name == "LTI Lightside":
        assumption = (
            "Assumption: the single 'Film Processing Only' price is "
            "applied to B&W until confirmed (plan 11.2)."
        )
        notes = f"{notes} {assumption}" if notes else assumption

    all_readings: list[Flow] = []

    dev_entries = _dev_entries(prices, confirmed, observed, turnaround, website)
    for dev in dev_entries:
        all_readings.extend(dev["price"])
    if dev_entries:
        lab["developing"] = dev_entries

    options = _scan_options(prices, confirmed, observed, drop_tiers, website)
    for scan in options:
        scan["_observed"] = observed  # internal, stripped before dump
        _scan_tweaks(scan, name)
        del scan["_observed"]
        for key, value in list(scan.items()):
            if value is None or (value in ([], "unknown") and key != "includes_dev"):
                del scan[key]
        all_readings.extend(scan["price"])
    if options:
        lab["roll_scans"] = options

    specialty, _ = _structural_options(name, observed, website)
    for special in specialty:
        for variant in special["variants"]:
            if "price" in variant:
                all_readings.extend(variant["price"])
    if specialty:
        lab["specialty_scans"] = specialty

    if notes:
        lab["notes"] = notes

    if proc_ids := [
        PROC_EQUIPMENT_MAP[i] for i in entry.get("proc_equipment", []) if i in PROC_EQUIPMENT_MAP
    ]:
        lab["processing_equipment"] = proc_ids

    if as_of := _as_of(all_readings):
        lab["prices_as_of"] = as_of
    _apply_shorthand(lab)
    return lab


def _cleanup(lab: dict) -> dict:
    """Drop empty values so the emitted YAML stays readable."""
    cleaned: dict = {}
    for key, value in lab.items():
        if value is None or value == [] or value == {}:
            continue
        if isinstance(value, dict):
            value = _cleanup(value)
            if not value:
                continue
        if isinstance(value, list):
            value = [_cleanup(v) if isinstance(v, dict) else v for v in value]
        cleaned[key] = value
    return cleaned


def write_equipment_ids(snapshot: dict) -> None:
    """Record Notion equipment page ids and their data/equipment.yaml ids."""
    ids: dict[str, list[str]] = {}
    for entry in snapshot["labs"]:
        for field in ("proc_equipment", "scan_equipment"):
            for equipment_id in entry.get(field) or []:
                ids.setdefault(equipment_id, []).append(entry["name"])
    lines = [
        "# Notion Equipment database page ids, mapped to data/equipment.yaml ids.",
        "# Resolved from Notion in Phase 1.",
        "",
    ]
    for equipment_id, users in sorted(ids.items()):
        mapped = PROC_EQUIPMENT_MAP.get(equipment_id) or SCANNER_MAP.get(equipment_id)
        suffix = f" -> {mapped}" if mapped else " -> UNMAPPED"
        lines.append(f"- {equipment_id}{suffix}: used by {', '.join(users)}")
    EQUIPMENT_IDS_DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_review_doc(migrated: list[tuple[str, dict]]) -> None:
    lines = [
        "# Notion migration review (plan 11.2)",
        "",
        f"Migrated {len(migrated)} labs from `data/snapshots/notion-labs-2024.yaml` "
        f"on {CHECK_DATE.isoformat()}, following the dating rule in plan 11.1.",
        "",
        "| Lab | Status | Prices | Remaining work |",
        "|---|---|---|---|",
    ]
    for name, lab in migrated:
        if "_reviewed" in lab:
            lines.append(
                f"| {name} | reviewed {lab['_reviewed']} | hand-maintained | "
                f"see data/labs/ (migration no longer regenerates it) |"
            )
            continue
        verified = lab.get("status") == "open"
        lines.append(
            f"| {name} | {'checked 2026-12-05' if verified else 'unverified'} "
            f"| {len(lab.get('developing', []))} dev, "
            f"{len(lab.get('roll_scans', []))} scan options | {TODO.get(name, '-')} |"
        )
    lines += [
        "",
        "## Notes for the review pass",
        "",
        "- Scan option labels Low/Medium/High are Notion tiers; replace them",
        "  with each lab's real options and file sizes (plan 11.2).",
        "- `includes_dev` is `unknown` everywhere; confirm per lab and per option.",
        "- Dropped per plan 11.3: Duggal, NYC Photo Lab, PhotoReal.",
        "- LTI Lightside: B&W developing price is an assumption (see its notes).",
        "- Pro Image: minimum_charge 20 comes from the site's '$20 minimum scan price'.",
        "- `equipment.yaml` is built from the Notion Equipment database; id mapping in",
        "  `scripts/notion-equipment-ids.txt`. Scanner refs are set only where a lab",
        "  note names the machine; assign the rest during review.",
        "- Coordinates are filled by `scripts/geocode.py` (Nominatim).",
        "",
    ]
    REVIEW_DOC.write_text("\n".join(lines), encoding="utf-8")


def existing_coords() -> dict[str, tuple[float, float]]:
    """Address -> (lat, lng) from lab files already on disk, so a
    regeneration never loses geocoded coordinates."""
    coords: dict[str, tuple[float, float]] = {}
    for path in sorted(LABS_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for location in data.get("locations", []):
            if location.get("lat") is not None and location.get("lng") is not None:
                coords[location["address"]] = (location["lat"], location["lng"])
    return coords


def main() -> None:
    snapshot = yaml.safe_load(SNAPSHOT.read_text(encoding="utf-8"))
    LABS_DIR.mkdir(parents=True, exist_ok=True)
    coords_by_address = existing_coords()
    migrated: list[tuple[str, dict]] = []
    for entry in snapshot["labs"]:
        name = NAME_FIXES.get(entry["name"], entry["name"])
        if name in DROPPED:
            print(f"dropped: {name}")
            continue
        if entry["name"] in REVIEWED:
            print(f"skipped (reviewed {REVIEWED[entry['name']]}): {name}")
            migrated.append((name, {"_reviewed": REVIEWED[entry["name"]]}))
            continue
        addresses = entry["address"]
        if isinstance(addresses, str):
            addresses = [addresses]
        lab_coords = {a: coords_by_address[a] for a in addresses if a in coords_by_address}
        lab = _cleanup(migrate_lab(entry, lab_coords))
        path = LABS_DIR / f"{slugify(name)}.yaml"
        header = (
            f"# {name}\n"
            f"# Migrated from the Notion database via the 2024 snapshot\n"
            f"# (data/snapshots/notion-labs-2024.yaml); see\n"
            f"# docs/migration-review.md for the per-lab review state.\n"
        )
        path.write_text(header + _dump(lab), encoding="utf-8")
        migrated.append((name, lab))
        print(f"wrote {path.relative_to(ROOT)}")
    write_equipment_ids(snapshot)
    write_review_doc(migrated)
    print(f"{len(migrated)} labs migrated; review doc at {REVIEW_DOC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
