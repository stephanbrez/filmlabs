"""Calculated values, never stored (plan section 6.5).

Everything here is derived from validated lab data; nothing in this
module is persisted to YAML. The scan resolution calculator (plan 2.3)
is built on the same functions, so its outputs are testable in Python
before the site ports them to TypeScript.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from .schema import (
    Developing,
    Lab,
    PriceKind,
    PriceReading,
    ResolutionSpec,
    RollScan,
    ScanVariant,
)

# Megapixel thresholds per size class (plan 6.5): upper bounds of S, M, L.
# 35mm: S < 4, M 4-12, L 12-30, XL >= 30. 120: S < 8, M 8-25, L 25-60, XL >= 60.
_SIZE_CLASS_BOUNDS: dict[str, tuple[float, float, float]] = {
    "35mm": (4, 12, 30),
    "120": (8, 25, 60),
}

CLASS_RANK = {"S": 0, "M": 1, "L": 2, "XL": 3}


def size_class(mp: float | None, film_format: str) -> str | None:
    """Size class from megapixels and film format (plan 6.5 table)."""
    if mp is None:
        return None
    bounds = _SIZE_CLASS_BOUNDS.get(film_format)
    if bounds is None:
        return None
    lower, middle, upper = bounds
    if mp < lower:
        return "S"
    if mp < middle:
        return "M"
    if mp < upper:
        return "L"
    return "XL"


# Standard print sizes in inches, smallest first (plan 2.3 outputs).
PRINT_SIZES_IN: tuple[tuple[int, int], ...] = (
    (4, 6),
    (5, 7),
    (8, 10),
    (11, 14),
    (16, 20),
    (20, 24),
    (24, 36),
)

# --- Scan size and depth (plan 6.5.2) -----------------------------------------


def _variant_matches(variant: ScanVariant, film_format: str, frame_size: str | None) -> bool:
    """A variant covers the format and frame size (plan 6.2)."""
    if variant.formats is not None and film_format not in variant.formats:
        return False
    return frame_size is None or frame_size in variant.frame_sizes or "all" in variant.frame_sizes


# Nominal image area per frame in mm (short side, long side); plan 6.5.2.
FRAME_MM: dict[str, tuple[float, float]] = {
    "35mm": (24.0, 36.0),
    "645": (41.5, 56.0),
    "6x6": (56.0, 56.0),
    "6x7": (56.0, 69.5),
    "6x8": (56.0, 76.0),
    "6x9": (56.0, 84.0),
    "6x12": (56.0, 112.0),
    "6x17": (56.0, 168.0),
}


def frame_aspect(film_format: str, frame_size: str | None = None) -> float | None:
    """Long side ÷ short side of the nominal frame, or None.

    120 needs a frame size; without one ("any"), 6x6 is assumed: its
    square shape gives the smallest megapixels for a given short side,
    so the reading never overstates.
    """
    key = (frame_size if frame_size in FRAME_MM else "6x6") if film_format == "120" else film_format
    geo = FRAME_MM.get(key)
    return None if geo is None else geo[1] / geo[0]


def _aspect_matches(published: float, frame: float) -> bool:
    """S1's ±5% shape test."""
    return abs(published - frame) / frame <= 0.05


def bits_per_channel(bit_depth: int | None) -> int | None:
    """Normalise a stored bit depth to bits per channel (plan 6.2): labs
    saying "24-bit" mean 8. The total-bit values stay readable until the
    Phase 2c data migration converts them, then the schema allows 8|16."""
    if bit_depth is None:
        return None
    return {24: 8, 48: 16}.get(bit_depth, bit_depth)


# Depth levels for display and the depth filter, lowest to highest (6.5.2).
# "TIFF, depth unknown" counts as 8-bit TIFF for filters (lower reading).
DEPTH_LEVELS = ("8-bit JPEG", "8-bit TIFF", "16-bit TIFF / raw")

# Confidence labels (plan 2.2, 6.5.2).
EXACT = "exact"
CONVERTED = "converted"
ESTIMATED = "estimated"
RANGE = "range"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Resolution:
    """Derived size and depth for a scan option in one film format
    (plan 6.5.2). ``mp`` is the lower reading: it decides the class,
    filters and "best"; ``mp_high`` is set only for a range."""

    mp: float | None
    mp_high: float | None
    confidence: str  # exact | converted | estimated | range | unknown
    rule: str | None  # the S-rule used, "S1".."S8"; None without a spec
    depth: str | None  # "8-bit JPEG", "8-bit TIFF", "16-bit TIFF", "raw", ...
    depth_level: int | None  # index into DEPTH_LEVELS; None = unknown
    depth_warning: str | None  # D3 bytes-per-pixel outside both bands
    pixels: tuple[int, int] | None  # published, or computed for S2/S3
    size_class: str | None  # class of the lower reading
    size_class_high: str | None  # class of the upper reading, ranges only


def _frame_key(film_format: str, frame_size: str | None) -> str | None:
    """The FRAME_MM key for a format and frame size; None without
    geometry (non-roll formats). 120 without a frame size uses 6x6."""
    if film_format == "120":
        return frame_size if frame_size in FRAME_MM else "6x6"
    return film_format if film_format in FRAME_MM else None


def _size_from_spec(
    spec: ResolutionSpec,
    frame_key: str | None,
    includes_35mm: bool,
    file_type: str | None,
    depth_bits: int | None,
) -> tuple[float | None, float | None, str, str | None, tuple[int, int] | None]:
    """Size rules S1-S8, first match wins (plan 6.5.2).

    ``frame_key`` is the FRAME_MM key for the format and frame size
    (None when there is no geometry, e.g. a non-roll format). Returns
    (mp_low, mp_high, confidence, rule, pixels). mp_low is None when the
    rule sets no size (S7, S8).
    """
    if frame_key is None:  # not a roll format; size classes don't apply
        return None, None, UNKNOWN, None, None
    short_mm, long_mm = FRAME_MM[frame_key]
    aspect = long_mm / short_mm
    if spec.pixels is not None:  # S1, then S4 for a different shape
        width, height = spec.pixels
        published_aspect = max(width, height) / min(width, height)
        mp = width * height / 1_000_000
        if _aspect_matches(published_aspect, aspect):
            return mp, None, EXACT, "S1", spec.pixels
        # S4: keep the published short side, apply this frame's aspect;
        # the short side gives the smallest plausible reading.
        short = float(min(width, height))
        long = short * aspect
        return short * long / 1_000_000, None, ESTIMATED, "S4", None
    if spec.megapixels is not None:
        # S1: a bare megapixels value is read as 35mm-shaped (3:2).
        total_px = spec.megapixels * 1_000_000
        short = (total_px / 1.5) ** 0.5
        if _aspect_matches(1.5, aspect):
            return spec.megapixels, None, EXACT, "S1", (round(short), round(short * 1.5))
        # S4 for other shapes: estimated from the 3:2 short side.
        long = short * aspect
        return short * long / 1_000_000, None, ESTIMATED, "S4", None
    if spec.short_side_px is not None:  # S2: applies to every frame size
        short = float(spec.short_side_px)
        long = short * aspect
        return (
            short * long / 1_000_000,
            None,
            CONVERTED,
            "S2",
            (
                spec.short_side_px,
                round(long),
            ),
        )
    if spec.long_side_px is not None:  # S5
        long = float(spec.long_side_px)
        if _aspect_matches(aspect, 1.5):
            # A 3:2 frame: the long side is this frame's own.
            short = long * short_mm / long_mm
            return short * long / 1_000_000, None, CONVERTED, "S5", (round(long), round(short))
        if includes_35mm:
            # The lab describes a 35mm shape: take its short side, then S4.
            short_35 = long / 1.5
            long_f = short_35 * aspect
            return short_35 * long_f / 1_000_000, None, ESTIMATED, "S5", None
        short = long * short_mm / long_mm
        return short * long / 1_000_000, None, CONVERTED, "S5", (round(short), round(long))
    if spec.dpi is not None:  # S3: each side = DPI x mm / 25.4
        px_long = spec.dpi * long_mm / 25.4
        px_short = spec.dpi * short_mm / 25.4
        return (
            px_long * px_short / 1_000_000,
            None,
            CONVERTED,
            "S3",
            (
                round(px_long),
                round(px_short),
            ),
        )
    if spec.file_size_mb is not None:
        if file_type == "tiff":  # S6: uncompressed TIFF
            if depth_bits is not None:
                # Depth known: one reading, bytes per pixel 3 or 6.
                bpp = 3 if depth_bits == 8 else 6
                return spec.file_size_mb / bpp, None, ESTIMATED, "S6", None
            # Depth unknown: a range of both readings; lower decides.
            return (
                spec.file_size_mb / 6,
                spec.file_size_mb / 3,
                RANGE,
                "S6",
                None,
            )
        # S7: JPEG or raw file size never sets size (compression varies).
        return None, None, UNKNOWN, "S7", None
    return None, None, UNKNOWN, "S8", None  # S8: nothing measurable


def _depth(
    file_type: str | None,
    depth_bits: int | None,
    mp_exact: float | None,
    file_size_mb: float | None,
) -> tuple[str | None, int | None, str | None]:
    """Depth rules D1-D5 (plan 6.5.2). Returns (label, level, warning);
    level is an index into DEPTH_LEVELS, None when unknown."""
    if file_type == "jpeg":  # D1: baseline JPEG is 8 bits per channel
        return "8-bit JPEG", 0, None
    if depth_bits is not None:  # D2
        if file_type == "tiff":
            return (f"{depth_bits}-bit TIFF", 1 if depth_bits == 8 else 2, None)
        return f"{depth_bits}-bit", 1 if depth_bits == 8 else 2, None
    if file_type == "raw":  # D4
        return "raw", 2, None
    if file_type == "tiff":
        if mp_exact is not None and file_size_mb is not None:  # D3
            bpp = file_size_mb / mp_exact
            if 2.55 <= bpp <= 3.45:
                return "8-bit TIFF", 1, None
            if 5.1 <= bpp <= 6.9:
                return "16-bit TIFF", 2, None
            return (
                None,
                None,
                f"TIFF bytes per pixel {bpp:.2f} fits neither 8- nor 16-bit "
                "(likely a compressed TIFF or a data error)",
            )
        return "TIFF, depth unknown", 1, None  # D5; lower reading for filters
    return None, None, None  # no file_type: depth unknown


def _spec_for(
    scan: RollScan, film_format: str, frame_size: str | None
) -> tuple[ResolutionSpec | None, list[str]]:
    """The resolution spec for a job: a matching variant's spec replaces
    the option's (plan 6.2). Without a frame size, the option's spec
    wins, else the variant reading with the smallest MP (never
    overstates). Returns (spec, the scope's formats)."""
    matching: list[tuple[ResolutionSpec, list[str]]] = []
    for variant in scan.variants or []:
        if variant.resolution is not None and _variant_matches(variant, film_format, frame_size):
            scope: list[str] = list(variant.formats) if variant.formats else list(scan.formats)
            matching.append((variant.resolution, scope))
    if frame_size is not None and matching:
        return matching[0]
    if scan.resolution is not None:
        return scan.resolution, list(scan.formats)
    if matching:
        file_type = scan.file_type
        depth_bits = bits_per_channel(scan.bit_depth)
        frame_key = _frame_key(film_format, frame_size)
        return min(
            matching,
            key=lambda item: (
                _size_from_spec(item[0], frame_key, "35mm" in item[1], file_type, depth_bits)[0]
                or 0.0
            ),
        )
    return None, list(scan.formats)


def _legacy_spec(scan: RollScan, film_format: str, frame_size: str | None) -> ResolutionSpec | None:
    """The pre-2c `pixels` / `file_size_mb` fields as a spec. Temporary:
    the Phase 2c data migration (step 3) moves them into `resolution`."""
    if frame_size is not None:
        for variant in scan.variants or []:
            if not _variant_matches(variant, film_format, frame_size):
                continue
            if variant.pixels is not None:
                return ResolutionSpec(pixels=variant.pixels)
            if variant.file_size_mb is not None:
                return ResolutionSpec(file_size_mb=variant.file_size_mb)
    if scan.file_size_mb is not None:
        return ResolutionSpec(file_size_mb=scan.file_size_mb)
    candidates = [v.pixels for v in scan.variants or [] if v.pixels is not None]
    if candidates:
        return ResolutionSpec(pixels=min(candidates, key=lambda p: p[0] * p[1]))
    return None


def derive_resolution(
    spec: ResolutionSpec | None,
    film_format: str,
    scope_formats: list[str],
    file_type: str | None,
    bit_depth: int | None,
    frame_size: str | None = None,
) -> Resolution:
    """Size (S1-S8) and depth (D1-D5) for one spec, format and frame size."""
    depth_bits = bits_per_channel(bit_depth)
    includes_35mm = "35mm" in scope_formats
    mp_low, mp_high, confidence, rule, pixels = _size_from_spec(
        spec or ResolutionSpec(not_published="n/a"),
        _frame_key(film_format, frame_size),
        includes_35mm,
        file_type,
        depth_bits,
    )
    if spec is None:
        rule = None
        confidence = UNKNOWN
    mp_exact = mp_low if confidence == EXACT else None
    depth, depth_level, depth_warning = _depth(
        file_type, depth_bits, mp_exact, spec.file_size_mb if spec else None
    )
    return Resolution(
        mp=mp_low,
        mp_high=mp_high,
        confidence=confidence,
        rule=rule,
        depth=depth,
        depth_level=depth_level,
        depth_warning=depth_warning,
        pixels=pixels,
        size_class=size_class(mp_low, film_format) if mp_low is not None else None,
        size_class_high=size_class(mp_high, film_format) if mp_high is not None else None,
    )


def resolution_for(scan: RollScan, film_format: str, frame_size: str | None = None) -> Resolution:
    """Derived size and depth for a scan option in one film format.

    Never None: an option with no size information comes back with
    confidence ``unknown`` (and whatever depth the file type gives).
    """
    spec, scope = _spec_for(scan, film_format, frame_size)
    if spec is None:
        spec = _legacy_spec(scan, film_format, frame_size)
        if spec is not None:
            scope = list(scan.formats)
    return derive_resolution(spec, film_format, scope, scan.file_type, scan.bit_depth, frame_size)


# --- Prices ------------------------------------------------------------------


def current_price(readings: list[PriceReading]) -> PriceReading:
    """The newest reading; the list is validated newest-first."""
    return readings[0]


def previous_price(readings: list[PriceReading]) -> PriceReading | None:
    return readings[1] if len(readings) > 1 else None


def price_change(readings: list[PriceReading]) -> float | None:
    """Newest minus previous reading, or None with fewer than two."""
    previous = previous_price(readings)
    if previous is None:
        return None
    return current_price(readings).amount - previous.amount


def _all_readings(lab: Lab) -> list[PriceReading]:
    readings: list[PriceReading] = []
    for dev in lab.developing:
        readings.extend(dev.price)
    for scan in lab.roll_scans:
        if scan.price:
            readings.extend(scan.price)
        for variant in scan.variants or []:
            readings.extend(variant.price)
        for add_on in scan.add_ons or []:
            readings.extend(add_on.price)
    for special in lab.specialty_scans:
        for special_variant in special.variants:
            if special_variant.price:
                readings.extend(special_variant.price)
    if lab.sheet_film and lab.sheet_film.price_per_sheet:
        readings.extend(lab.sheet_film.price_per_sheet)
    return readings


def last_verified(lab: Lab) -> date | None:
    """Newest price reading date anywhere in the lab file (plan 6.5)."""
    dates = [r.date for r in _all_readings(lab)]
    return max(dates) if dates else None


def price_per_mp(price: float, resolution: Resolution | None) -> float | None:
    """Current price per megapixel (plan 6.5); the lower reading of a
    range. None when the size is unknown."""
    if resolution is None or resolution.mp is None or resolution.mp <= 0:
        return None
    return price / resolution.mp


def job_total(
    developing: float | None,
    scan: float,
    includes_dev: bool | str,
) -> tuple[float | None, bool]:
    """Total for developing + scan (plan 6.5).

    Returns ``(total, dev_unknown)``. ``total`` is None when the scan
    price may exclude developing and developing has no price of its own;
    ``dev_unknown`` marks totals shown with the "may exclude developing"
    warning.
    """
    if includes_dev is True:
        return scan, False
    if includes_dev is False and developing is not None:
        return developing + scan, False
    if includes_dev is False:
        return None, True
    if developing is not None:
        return developing + scan, True  # may double-count: scan may include dev
    return None, True


def scan_reading_for(
    scan: RollScan,
    frame_size: str | None = None,
    film_format: str | None = None,
    process: str | None = None,
) -> PriceReading | None:
    """Current price reading for one frame size, or the cheapest across variants.

    ``frame_size=None`` means "any": the minimum current price across
    variants. Option-level prices apply to all frame sizes. Variants
    that narrow ``formats`` or ``processes`` are skipped unless they
    cover the given format and process. None when no variant covers
    the job.
    """
    if scan.price:
        return current_price(scan.price)
    matches = [
        current_price(variant.price)
        for variant in scan.variants or []
        if (film_format is None or variant.formats is None or film_format in variant.formats)
        and (process is None or variant.processes is None or process in variant.processes)
        and (
            frame_size is None or frame_size in variant.frame_sizes or "all" in variant.frame_sizes
        )
    ]
    return min(matches, key=lambda r: r.amount) if matches else None


def scan_price_for(
    scan: RollScan,
    frame_size: str | None = None,
    film_format: str | None = None,
    process: str | None = None,
) -> float | None:
    """Current price for one frame size, or the cheapest across variants."""
    reading = scan_reading_for(scan, frame_size, film_format, process)
    return reading.amount if reading else None


def scan_price_range(scan: RollScan) -> tuple[float, float] | None:
    """(min, max) current price across variants, for "$15-22" display."""
    if scan.price:
        value = current_price(scan.price).amount
        return value, value
    values = [current_price(v.price).amount for v in (scan.variants or [])]
    return (min(values), max(values)) if values else None


def dev_for(lab: Lab, film_format: str, process: str) -> Developing | None:
    """The developing entry for a format and process, if the lab has one."""
    return next(
        (d for d in lab.developing if d.format == film_format and d.process == process), None
    )


def roll_scans_for(lab: Lab, film_format: str, process: str) -> list[RollScan]:
    """Per-roll scan options that can do this format and process."""
    return [
        scan
        for scan in lab.roll_scans
        if scan.billing == "per_roll" and film_format in scan.formats and process in scan.processes
    ]


# --- Standard quotes (plan 6.5.1) ---------------------------------------------
#
# A standard quote prices one job at one lab the same way for every lab,
# whatever shape the lab's menu is. It is the only input to the finder,
# the price grid and the compare page; the TypeScript port in
# site/src/lib/derive.ts must match this code exactly (its tests check
# against the output of build_quotes_json).

QUOTE_LEVELS = ("S", "M", "L", "XL", "unknown")

QuotePath = Literal["dev_only", "bundle", "separate", "unknown"]


@dataclass(frozen=True)
class Quote:
    """One purchase path for one job at one scan option."""

    path: QuotePath
    total: float | None  # None only for unknown includes_dev without a dev price
    dev_part: float | None  # published dev price, or the bundle's implied one
    scan_part: float | None  # published scan price, or implied (bundle minus dev)
    implied: bool  # scan_part is calculated, not published
    kind: PriceKind  # "from" when any contributing reading is a minimum
    dev_unknown: bool  # includes_dev: unknown; total "may exclude developing"
    other_total: float | None  # the pricier path at the same level, when both exist
    option: RollScan | None  # None for dev_only
    resolution: Resolution | None
    date: date | None  # newest contributing reading date
    turnaround: str | None  # the developing entry's turnaround for the job


def _option_quote(
    scan: RollScan,
    film_format: str,
    process: str,
    frame_size: str | None,
    resolution: Resolution | None,
    dev_reading: PriceReading | None,
    turnaround: str | None,
) -> Quote | None:
    """Quote for one scan option under one purchase path (plan 6.5.1)."""
    reading = scan_reading_for(scan, frame_size, film_format, process)
    if reading is None:
        return None
    dev_amount = dev_reading.amount if dev_reading else None
    dev_from = dev_reading is not None and dev_reading.kind == "from"
    kind: PriceKind = "from" if dev_from or reading.kind == "from" else "exact"
    date_ = reading.date
    if dev_reading and dev_reading.date > date_:
        date_ = dev_reading.date
    if scan.includes_dev is True:
        if dev_amount is not None:
            return Quote(
                path="bundle",
                total=reading.amount,
                dev_part=dev_amount,
                scan_part=reading.amount - dev_amount,
                implied=True,
                kind=kind,
                dev_unknown=False,
                other_total=None,
                option=scan,
                resolution=resolution,
                date=date_,
                turnaround=turnaround,
            )
        # bundle $18.90 · dev not sold separately
        return Quote(
            path="bundle",
            total=reading.amount,
            dev_part=None,
            scan_part=None,
            implied=False,
            kind=reading.kind,
            dev_unknown=False,
            other_total=None,
            option=scan,
            resolution=resolution,
            date=date_,
            turnaround=turnaround,
        )
    if scan.includes_dev is False:
        if dev_amount is None:
            return None  # scan is sold on its own but the lab has no dev price
        return Quote(
            path="separate",
            total=dev_amount + reading.amount,
            dev_part=dev_amount,
            scan_part=reading.amount,
            implied=False,
            kind=kind,
            dev_unknown=False,
            other_total=None,
            option=scan,
            resolution=resolution,
            date=date_,
            turnaround=turnaround,
        )
    # includes_dev unknown: developing + option price, marked (plan 2.2).
    return Quote(
        path="unknown",
        total=dev_amount + reading.amount if dev_amount is not None else None,
        dev_part=dev_amount,
        scan_part=reading.amount,
        implied=False,
        kind=kind,
        dev_unknown=True,
        other_total=None,
        option=scan,
        resolution=resolution,
        date=date_,
        turnaround=turnaround,
    )


def scan_candidates(
    lab: Lab, film_format: str, process: str, frame_size: str | None = None
) -> list[Quote]:
    """One quote per per-roll scan option that can do the job."""
    dev = dev_for(lab, film_format, process)
    dev_reading = current_price(dev.price) if dev and dev.price else None
    turnaround = dev.turnaround if dev else None
    candidates: list[Quote] = []
    for scan in roll_scans_for(lab, film_format, process):
        resolution = resolution_for(scan, film_format, frame_size)
        quote = _option_quote(
            scan, film_format, process, frame_size, resolution, dev_reading, turnaround
        )
        if quote is not None:
            candidates.append(quote)
    return candidates


def standard_quotes(
    lab: Lab, film_format: str, process: str, frame_size: str | None = None
) -> dict[str, Quote | None]:
    """The quote for every scan level of a job (plan 6.5.1).

    Keys: "dev_only" plus the size classes of QUOTE_LEVELS. The quote
    for a level is the cheapest purchase path among the options at that
    level; when both a bundle and a separate path exist, the cheaper one
    wins and ``other_total`` keeps the other's total (plan 2.2).
    """
    quotes: dict[str, Quote | None] = {level: None for level in ("dev_only", *QUOTE_LEVELS)}
    dev = dev_for(lab, film_format, process)
    dev_reading = current_price(dev.price) if dev and dev.price else None
    if dev_reading is not None:
        quotes["dev_only"] = Quote(
            path="dev_only",
            total=dev_reading.amount,
            dev_part=dev_reading.amount,
            scan_part=None,
            implied=False,
            kind=dev_reading.kind,
            dev_unknown=False,
            other_total=None,
            option=None,
            resolution=None,
            date=dev_reading.date,
            turnaround=dev.turnaround if dev else None,
        )
    by_level: dict[str, list[Quote]] = {level: [] for level in QUOTE_LEVELS}
    for quote in scan_candidates(lab, film_format, process, frame_size):
        resolution = quote.resolution
        level = resolution.size_class if resolution and resolution.size_class else "unknown"
        by_level[level].append(quote)
    for level, pool in by_level.items():
        priced = [q for q in pool if q.total is not None]
        if not priced:
            quotes[level] = pool[0] if pool else None  # unknown dev, no total
            continue
        best = min(priced, key=lambda q: (q.total, q.option.label if q.option else ""))
        others = [q for q in priced if q.path != best.path]
        other_totals = [q.total for q in others if q.total is not None]
        quotes[level] = replace(best, other_total=min(other_totals) if other_totals else None)
    return quotes


@dataclass(frozen=True)
class JobMatch:
    """The finder's answer for one job at one lab (plan 2.1)."""

    can_do: bool
    total: float | None
    kind: PriceKind
    dev_unknown: bool
    dev: float | None  # the lab's published developing price, if any
    dev_kind: PriceKind
    quote: Quote | None  # the winning quote; scan info hangs off it
    turnaround: str | None


def match_job(
    lab: Lab,
    film_format: str,
    process: str,
    frame_size: str | None = None,
    scan: str = "cheapest",  # none | cheapest | best | >=S | >=M | >=L | >=XL
) -> JobMatch:
    """The Python reference for the site's ``matchJob`` (plan 2.1, 6.5.1)."""
    quotes = standard_quotes(lab, film_format, process, frame_size)
    dev_quote = quotes["dev_only"]
    dev = dev_quote.total if dev_quote else None
    dev_kind = dev_quote.kind if dev_quote else "exact"
    turnaround = dev_quote.turnaround if dev_quote else None

    def no_match() -> JobMatch:
        return JobMatch(False, None, "exact", False, dev, dev_kind, None, turnaround)

    if scan == "none":
        if dev_quote is None:
            return no_match()
        return JobMatch(
            True, dev_quote.total, dev_quote.kind, False, dev, dev_kind, dev_quote, turnaround
        )

    candidates = scan_candidates(lab, film_format, process, frame_size)
    if scan == "cheapest":
        pool = candidates
    elif scan.startswith(">="):
        min_rank = CLASS_RANK[scan[2:]]
        pool = [
            q
            for q in candidates
            if q.resolution
            and q.resolution.size_class
            and CLASS_RANK[q.resolution.size_class] >= min_rank
        ]
    elif scan == "best":
        # Highest size class the lab offers (lower reading), then the
        # larger megapixels, then the higher depth level; price only
        # breaks ties (plan 2.1, 6.5). Options with no size information
        # are never best if a sized option exists.
        sized: list[tuple[str, float, int, Quote]] = []
        for q in candidates:
            res = q.resolution
            if res is not None and res.size_class is not None:
                sized.append((res.size_class, res.mp or 0.0, res.depth_level or -1, q))
        if sized:
            top_rank = max(CLASS_RANK[cls] for cls, _, _, _ in sized)
            top_pool = [(mp, lvl, q) for cls, mp, lvl, q in sized if CLASS_RANK[cls] == top_rank]
            largest = max(mp for mp, _, _ in top_pool)
            top_pool = [(mp, lvl, q) for mp, lvl, q in top_pool if mp == largest]
            deepest = max(lvl for _, lvl, _ in top_pool)
            pool = [q for _, lvl, q in top_pool if lvl == deepest]
        else:
            pool = candidates
    else:
        raise ValueError(f"unknown scan choice {scan!r}")
    if not pool:
        return no_match()
    priced = [q for q in pool if q.total is not None]
    if not priced:
        # Only unknown-dev options with no dev price: can do it, no total.
        return JobMatch(True, None, "exact", True, dev, dev_kind, pool[0], turnaround)
    best_quote = min(priced, key=lambda q: (q.total, q.option.label if q.option else ""))
    return JobMatch(
        True,
        best_quote.total,
        best_quote.kind,
        best_quote.dev_unknown,
        dev,
        dev_kind,
        best_quote,
        turnaround,
    )


# --- Resolution calculator (plan 2.3) ----------------------------------------


def print_at_dpi(pixels: tuple[int, int], dpi: int) -> tuple[float, float]:
    """Print dimensions in inches at a given DPI."""
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    return pixels[0] / dpi, pixels[1] / dpi


def largest_standard_print(pixels: tuple[int, int], dpi: int) -> tuple[int, int] | None:
    """Largest standard print size that fits, orientation-insensitive.

    A 0.1 inch tolerance absorbs rounding at common resolutions.
    """
    width_in, height_in = print_at_dpi(pixels, dpi)
    lo, hi = min(width_in, height_in), max(width_in, height_in)
    best: tuple[int, int] | None = None
    for size in PRINT_SIZES_IN:
        short, long = min(size), max(size)
        if short <= lo + 0.1 and long <= hi + 0.1:
            best = size
    return best


def calculator_report(
    spec: ResolutionSpec,
    bit_depth: int | None,
    file_type: str | None,
    film_format: str,
) -> dict[str, object]:
    """Everything the scan guide's calculator shows for one input set
    (plan 2.3). Built on the same S/D rules that classify lab scans, so
    the guide and the site cannot disagree."""
    resolution = derive_resolution(spec, film_format, [film_format], file_type, bit_depth)
    report: dict[str, object] = {
        "megapixels": resolution.mp,
        "megapixels_high": resolution.mp_high,
        "confidence": resolution.confidence,
        "rule": resolution.rule,
        "size_class": resolution.size_class,
        "size_class_high": resolution.size_class_high,
        "depth": resolution.depth,
        "depth_level": resolution.depth_level,
        "pixels": resolution.pixels,
    }
    if resolution.pixels is not None:
        for dpi in (300, 200):
            width_in, height_in = print_at_dpi(resolution.pixels, dpi)
            report[f"print_{dpi}dpi"] = {
                "inches": (round(width_in, 1), round(height_in, 1)),
                "standard": largest_standard_print(resolution.pixels, dpi),
            }
    return report
