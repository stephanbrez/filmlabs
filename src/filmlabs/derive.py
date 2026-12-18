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

# --- Scan levels: online, print size, detail (plan 6.5.3) ---------------------
#
# Three measures, all from the frame's pixel dimensions (6.5.2), kept
# separate and never merged. They replace the retired S/M/L/XL classes.

# 1. Online level: the short side must reach the width Instagram
# displays. Source: Instagram Help Center, "Image resolution of photos
# you share on Instagram" — "If you share a photo at a higher
# resolution, we size it down to a width of 1080 pixels."
# https://help.instagram.com/1631821640426723
ONLINE_WIDTH_PX = 1080

# 3. Detail captured. Full-detail reference DPI (R): the scanning
# resolution that captures most of what a negative holds. Source:
# R.N. Clark, "Scanner Detail" (https://clarkvision.com/articles/scandetail/):
# drum scans of fine-grained film show "only a slight increase in detail
# from 4000 to 6000 DPI", and a 4000 dpi scan "come[s] close but does not
# get all the detail on the film" — the remaining gain matters mainly for
# enlargements beyond 11x14. So 4000 DPI captures most of what a negative
# holds.
DETAIL_REFERENCE_DPI = 4000.0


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

# Ordering of the standard print sizes, for "prints up to" filtering and
# the "biggest scan" ordering (plan 2.1, 6.5).
PRINT_ORDER: dict[tuple[int, int], int] = {size: i for i, size in enumerate(PRINT_SIZES_IN)}

PRINT_LABEL: dict[tuple[int, int], str] = {
    (4, 6): "4×6",
    (5, 7): "5×7",
    (8, 10): "8×10",
    (11, 14): "11×14",
    (16, 20): "16×20",
    (20, 24): "20×24",
    (24, 36): "24×36",
}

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

# Detail levels (plan 6.5.3). "Beyond 35mm" applies to 120 only,
# "Partial detail" to 35mm only; rank orders them for "biggest scan".
DETAIL_FULL = "Full detail"
DETAIL_BEYOND_35MM = "Beyond 35mm"
DETAIL_LESS_THAN_35MM = "Less detail than a 35mm scan"
DETAIL_PARTIAL = "Partial detail"

DETAIL_RANK: dict[str, int] = {
    DETAIL_FULL: 2,
    DETAIL_BEYOND_35MM: 1,
    DETAIL_LESS_THAN_35MM: 0,
    DETAIL_PARTIAL: 0,
}

# 35mm full-detail pixels (P35, plan 6.5.3): a 35mm frame at R, the
# minimum megapixels for "Beyond 35mm" on 120.
P35_MP = (
    (FRAME_MM["35mm"][0] * DETAIL_REFERENCE_DPI / 25.4)
    * (FRAME_MM["35mm"][1] * DETAIL_REFERENCE_DPI / 25.4)
    / 1_000_000
)


def full_detail_mp(film_format: str, frame_size: str | None = None) -> float | None:
    """Frame area at the reference DPI: the megapixels a frame needs for
    "Full detail" (plan 6.5.3). None without frame geometry."""
    key = _frame_key(film_format, frame_size)
    if key is None:
        return None
    short_mm, long_mm = FRAME_MM[key]
    return (
        (short_mm * DETAIL_REFERENCE_DPI / 25.4)
        * (long_mm * DETAIL_REFERENCE_DPI / 25.4)
        / 1_000_000
    )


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
    (plan 6.5.2). ``mp`` is the lower reading: it decides the levels,
    filters and "biggest"; ``mp_high`` is set only for a range. The
    6.5.3 measures use the lower reading."""

    mp: float | None
    mp_high: float | None
    confidence: str  # exact | converted | estimated | range | unknown
    rule: str | None  # the S-rule used, "S1".."S8"; None without a spec
    depth: str | None  # "8-bit JPEG", "8-bit TIFF", "16-bit TIFF", "raw", ...
    depth_level: int | None  # index into DEPTH_LEVELS; None = unknown
    depth_warning: str | None  # D3 bytes-per-pixel outside both bands
    pixels: tuple[int, int] | None  # published, or computed for S2/S3
    online: bool | None  # short side >= ONLINE_WIDTH_PX; None = no size
    print_size: tuple[int, int] | None  # largest standard print at 300 DPI
    print_size_high: tuple[int, int] | None  # upper reading, ranges only
    effective_dpi: float | None  # lower per-axis DPI from the negative
    detail: str | None  # a DETAIL_* level; None without a size


def _frame_px(
    mp_low: float | None,
    pixels: tuple[int, int] | None,
    frame_key: str | None,
    exact: bool = True,
) -> tuple[float, float] | None:
    """(short, long) px of the frame, from the published dimensions when
    they are known, else the lower megapixels laid out on the frame's
    aspect (plan 6.5.3 "Pixel dimensions per frame"). The mp-derived
    dimensions are unrounded; pass ``exact=False`` for a converted
    reading so its rounded pixel dims don't shift the effective DPI.
    None without a size or geometry."""
    if mp_low is None or frame_key is None:
        return None
    if pixels is not None and exact:
        return (float(min(pixels)), float(max(pixels)))
    aspect = FRAME_MM[frame_key][1] / FRAME_MM[frame_key][0]
    short = (mp_low * 1_000_000 / aspect) ** 0.5
    return short, short * aspect


def _effective_dpi(dims: tuple[float, float], frame_key: str) -> float:
    """Lower per-axis DPI (plan 6.5.3): each axis's pixels over the
    frame's mm on that axis."""
    short_mm, long_mm = FRAME_MM[frame_key]
    short_px, long_px = dims
    return min(short_px / (short_mm / 25.4), long_px / (long_mm / 25.4))


def _detail_level(mp_low: float | None, dpi: float | None, film_format: str) -> str | None:
    """Detail captured from the negative (plan 6.5.3). The 120 levels
    compare against a full 35mm scan (P35); 35mm below R is "Partial
    detail". Needs both a size and frame geometry."""
    if mp_low is None or dpi is None:
        return None
    # 1e-9 absorbs float error (a 4000 DPI scan converts to 3999.9999...).
    if dpi >= DETAIL_REFERENCE_DPI - 1e-9:
        return DETAIL_FULL
    if film_format == "120":
        return DETAIL_BEYOND_35MM if mp_low >= P35_MP else DETAIL_LESS_THAN_35MM
    return DETAIL_PARTIAL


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


def derive_resolution(
    spec: ResolutionSpec | None,
    film_format: str,
    scope_formats: list[str],
    file_type: str | None,
    bit_depth: int | None,
    frame_size: str | None = None,
) -> Resolution:
    """Size (S1-S8) and depth (D1-D5) for one spec, format and frame size,
    plus the 6.5.3 measures from the resulting dimensions."""
    depth_bits = bits_per_channel(bit_depth)
    includes_35mm = "35mm" in scope_formats
    frame_key = _frame_key(film_format, frame_size)
    mp_low, mp_high, confidence, rule, pixels = _size_from_spec(
        spec or ResolutionSpec(not_published="n/a"),
        frame_key,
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
    dims = _frame_px(mp_low, pixels, frame_key, exact=confidence == EXACT)
    online = bool(dims[0] >= ONLINE_WIDTH_PX) if dims else None
    print_size = largest_standard_print((round(dims[0]), round(dims[1])), 300) if dims else None
    print_size_high = None
    if mp_high is not None and frame_key is not None:
        high_dims = _frame_px(mp_high, None, frame_key)
        if high_dims is not None:
            print_size_high = largest_standard_print(
                (round(high_dims[0]), round(high_dims[1])), 300
            )
    dpi = _effective_dpi(dims, frame_key) if dims and frame_key else None
    return Resolution(
        mp=mp_low,
        mp_high=mp_high,
        confidence=confidence,
        rule=rule,
        depth=depth,
        depth_level=depth_level,
        depth_warning=depth_warning,
        pixels=pixels,
        online=online,
        print_size=print_size,
        print_size_high=print_size_high,
        effective_dpi=dpi,
        detail=_detail_level(mp_low, dpi, film_format),
    )


def resolution_for(scan: RollScan, film_format: str, frame_size: str | None = None) -> Resolution:
    """Derived size and depth for a scan option in one film format.

    Never None: an option with no size information comes back with
    confidence ``unknown`` (and whatever depth the file type gives).
    """
    spec, scope = _spec_for(scan, film_format, frame_size)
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
        (
            d
            for d in lab.developing
            if not d.ended and d.format == film_format and d.process == process
        ),
        None,
    )


def roll_scans_for(lab: Lab, film_format: str, process: str) -> list[RollScan]:
    """Per-roll scan options that can do this format and process."""
    return [
        scan
        for scan in lab.roll_scans
        if scan.billing == "per_roll"
        and not scan.ended
        and film_format in scan.formats
        and process in scan.processes
    ]


# --- Standard quotes (plan 6.5.1) ---------------------------------------------
#
# A standard quote prices one job at one lab the same way for every lab,
# whatever shape the lab's menu is. It is the only input to the finder,
# the price grid and the compare page; the TypeScript port in
# site/src/lib/derive.ts must match this code exactly (its tests check
# against the output of build_quotes_json).

# Scan uses (plan 2.1, 6.5.1): what the scan is for. "prints-<w>x<h>"
# (one per PRINT_SIZES_IN) selects scans that fill that print at 300 DPI.
SCAN_USES = ("online", "cheapest", "full-detail", "biggest")
PRINT_USES = tuple(f"prints-{w}x{h}" for w, h in PRINT_SIZES_IN)
ALL_SCAN_USES = (*SCAN_USES, *PRINT_USES)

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


def _print_size_of_use(use: str) -> tuple[int, int]:
    """The print size of a "prints-<w>x<h>" use."""
    w, h = use[len("prints-") :].split("x")
    return int(w), int(h)


def _qualifies(quote: Quote, use: str) -> bool:
    """Whether a scan quote qualifies for a use (plan 6.5.1): by its
    6.5.3 measures, lower reading. Every scan qualifies for *cheapest,
    any size*; options with no size qualify for no other use."""
    resolution = quote.resolution
    if use == "cheapest":
        return True
    if resolution is None or resolution.mp is None:
        return False
    if use == "online":
        return bool(resolution.online)
    if use == "full-detail":
        return resolution.detail == DETAIL_FULL
    if use == "biggest":
        return True  # every sized option is in the running; ordering picks
    if use.startswith("prints-"):
        wanted = _print_size_of_use(use)
        return (
            resolution.print_size is not None
            and PRINT_ORDER[resolution.print_size] >= PRINT_ORDER[wanted]
        )
    raise ValueError(f"unknown scan use {use!r}")


def _biggest_key(quote: Quote) -> tuple[object, ...]:
    """The "biggest scan" ordering (plan 6.5): largest print (lower
    reading), then the higher detail level, then the larger megapixels,
    then the higher depth level; lowest total breaks ties."""
    resolution = quote.resolution
    if resolution is None or resolution.print_size is None:
        # Unsized options rank below every sized one (min() semantics:
        # smaller key wins, so unsized must be the LARGEST key).
        label = quote.option.label if quote.option else ""
        return (10**9, 10**9, 0.0, -1, quote.total or 0.0, label)
    return (
        -PRINT_ORDER[resolution.print_size],
        -(DETAIL_RANK[resolution.detail] if resolution.detail else -1),
        -(resolution.mp or 0.0),
        -(resolution.depth_level if resolution.depth_level is not None else -1),
        quote.total if quote.total is not None else float("inf"),
        quote.option.label if quote.option else "",
    )


def _best_quote(pool: list[Quote], biggest: bool = False) -> Quote | None:
    """The quote a use returns: the cheapest qualifying purchase path,
    except *biggest*, which takes the 6.5 ordering. When both a bundle
    and a separate path exist, the cheaper one wins and ``other_total``
    keeps the other's total (plan 2.2)."""
    priced = [q for q in pool if q.total is not None]
    if not priced:
        return pool[0] if pool else None  # unknown dev, no total
    if biggest:
        best = min(priced, key=_biggest_key)
    else:
        best = min(priced, key=lambda q: (q.total, q.option.label if q.option else ""))
    others = [q for q in priced if q.path != best.path]
    other_totals = [q.total for q in others if q.total is not None]
    return replace(best, other_total=min(other_totals) if other_totals else None)


def standard_quotes(
    lab: Lab, film_format: str, process: str, frame_size: str | None = None
) -> dict[str, Quote | None]:
    """The quote for every scan use of a job (plan 6.5.1). Keys:
    "dev_only" plus the uses of ALL_SCAN_USES."""
    quotes: dict[str, Quote | None] = {"dev_only": None}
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
    candidates = scan_candidates(lab, film_format, process, frame_size)
    for use in ALL_SCAN_USES:
        pool = [q for q in candidates if _qualifies(q, use)]
        quotes[use] = _best_quote(pool, biggest=use == "biggest")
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


def quote_for_use(
    lab: Lab,
    film_format: str,
    process: str,
    frame_size: str | None,
    use: str,
    min_detail_rank: int = 0,
) -> Quote | None:
    """The quote for a use among scans that also reach a detail level
    (plan 2.1's 120 grouping): the finder's "Keeps 120's extra detail"
    group shows each lab's cheapest scan that fills the print *and* is
    at least "Beyond 35mm" (rank >= 1). Same purchase-path rules as
    standard_quotes (6.5.1)."""
    candidates = [
        q
        for q in scan_candidates(lab, film_format, process, frame_size)
        if _qualifies(q, use)
        and q.resolution is not None
        and q.resolution.detail is not None
        and DETAIL_RANK[q.resolution.detail] >= min_detail_rank
    ]
    return _best_quote(candidates, biggest=use == "biggest")


def match_job(
    lab: Lab,
    film_format: str,
    process: str,
    frame_size: str | None = None,
    use: str = "online",
    min_detail_rank: int = 0,
) -> JobMatch:
    """The Python reference for the site's ``matchJob`` (plan 2.1, 6.5.1).

    ``use`` is "none" (develop only), one of ALL_SCAN_USES, or
    "prints-<w>x<h>" for a print size (plan 6.5.3)."""
    quotes = standard_quotes(lab, film_format, process, frame_size)
    dev_quote = quotes["dev_only"]
    dev = dev_quote.total if dev_quote else None
    dev_kind = dev_quote.kind if dev_quote else "exact"
    turnaround = dev_quote.turnaround if dev_quote else None

    def no_match() -> JobMatch:
        return JobMatch(False, None, "exact", False, dev, dev_kind, None, turnaround)

    if use == "none":
        if dev_quote is None:
            return no_match()
        return JobMatch(
            True, dev_quote.total, dev_quote.kind, False, dev, dev_kind, dev_quote, turnaround
        )
    if use not in quotes:
        raise ValueError(f"unknown scan use {use!r}")
    quote = (
        quotes[use]
        if min_detail_rank == 0
        else quote_for_use(lab, film_format, process, frame_size, use, min_detail_rank)
    )
    if quote is None:
        return no_match()
    if quote.total is None:
        # Only unknown-dev options with no dev price: can do it, no total.
        return JobMatch(True, None, "exact", True, dev, dev_kind, quote, turnaround)
    return JobMatch(
        True,
        quote.total,
        quote.kind,
        quote.dev_unknown,
        dev,
        dev_kind,
        quote,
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
    frame_size: str | None = None,
) -> dict[str, object]:
    """Everything the scan guide's calculator shows for one input set
    (plan 2.3). Built on the same S/D rules that classify lab scans, so
    the guide and the site cannot disagree."""
    resolution = derive_resolution(
        spec, film_format, [film_format], file_type, bit_depth, frame_size
    )
    report: dict[str, object] = {
        "megapixels": resolution.mp,
        "megapixels_high": resolution.mp_high,
        "confidence": resolution.confidence,
        "rule": resolution.rule,
        "online": resolution.online,
        "largest_print": resolution.print_size,
        "largest_print_high": resolution.print_size_high,
        "effective_dpi": round(resolution.effective_dpi, 1)
        if resolution.effective_dpi is not None
        else None,
        "detail": resolution.detail,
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
