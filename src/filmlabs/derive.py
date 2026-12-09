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

from .schema import Developing, Lab, PriceKind, PriceReading, RollScan, ScanVariant

# Megapixel thresholds per size class (plan 6.5): upper bounds of S, M, L.
# 35mm: S < 4, M 4-12, L 12-30, XL >= 30. 120: S < 8, M 8-25, L 25-60, XL >= 60.
_SIZE_CLASS_BOUNDS: dict[str, tuple[float, float, float]] = {
    "35mm": (4, 12, 30),
    "120": (8, 25, 60),
}

CLASS_RANK = {"S": 0, "M": 1, "L": 2, "XL": 3}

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


@dataclass(frozen=True)
class Resolution:
    """Resolution information for a scan option in one film format."""

    megapixels: float
    estimated: bool
    pixels: tuple[int, int] | None
    size_class: str | None  # None for formats without a class table


def megapixels(
    *,
    pixels: tuple[int, int] | None = None,
    file_size_mb: float | None = None,
    bit_depth: int | None = None,
    file_type: str | None = None,
) -> tuple[float, bool] | None:
    """Megapixels from stored dimensions, else estimated from file size.

    Unknown bit depth: assume 24-bit for JPEG, 48-bit for TIFF, 24-bit
    otherwise; the result is marked estimated (plan 6.5).
    """
    if pixels is not None:
        return pixels[0] * pixels[1] / 1_000_000, False
    if file_size_mb is None:
        return None
    if bit_depth is not None:
        return file_size_mb * 8 / bit_depth, False
    depth = 48 if file_type == "tiff" else 24
    return file_size_mb * 8 / depth, True


def size_class(megapixels_: float, film_format: str) -> str | None:
    """Size class from megapixels and film format (plan 6.5 table)."""
    bounds = _SIZE_CLASS_BOUNDS.get(film_format)
    if bounds is None:
        return None
    lower, middle, upper = bounds
    if megapixels_ < lower:
        return "S"
    if megapixels_ < middle:
        return "M"
    if megapixels_ < upper:
        return "L"
    return "XL"


def _variant_matches(variant: ScanVariant, film_format: str, frame_size: str | None) -> bool:
    """A variant covers the format and frame size (plan 6.2)."""
    if variant.formats is not None and film_format not in variant.formats:
        return False
    return frame_size is None or frame_size in variant.frame_sizes or "all" in variant.frame_sizes


def resolution_for(
    scan: RollScan, film_format: str, frame_size: str | None = None
) -> Resolution | None:
    """Resolution for a scan option in one film format, or None.

    ``frame_size`` selects a matching variant's published pixel
    dimensions or file-size override (plan 6.2); without it the
    option-level file size or smallest variant is used.
    """
    variant_pixels = [v.pixels for v in (scan.variants or []) if v.pixels is not None]
    if frame_size is not None:
        for variant in scan.variants or []:
            if not _variant_matches(variant, film_format, frame_size):
                continue
            if variant.pixels is not None:
                width, height = variant.pixels
                return Resolution(
                    megapixels=width * height / 1_000_000,
                    estimated=False,
                    pixels=variant.pixels,
                    size_class=size_class(width * height / 1_000_000, film_format),
                )
            if variant.file_size_mb is not None:
                mp = megapixels(
                    pixels=None,
                    file_size_mb=variant.file_size_mb,
                    bit_depth=scan.bit_depth,
                    file_type=scan.file_type,
                )
                if mp is not None:
                    value, estimated = mp
                    return Resolution(
                        megapixels=value,
                        estimated=estimated,
                        pixels=None,
                        size_class=size_class(value, film_format),
                    )
    mp = megapixels(
        pixels=None,
        file_size_mb=scan.file_size_mb,
        bit_depth=scan.bit_depth,
        file_type=scan.file_type,
    )
    if mp is None and variant_pixels:
        width, height = min(variant_pixels, key=lambda p: p[0] * p[1])
        mp = width * height / 1_000_000, False
    if mp is None:
        return None
    value, estimated = mp
    return Resolution(
        megapixels=value,
        estimated=estimated,
        pixels=min(variant_pixels, key=lambda p: p[0] * p[1]) if variant_pixels else None,
        size_class=size_class(value, film_format),
    )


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


def price_per_mb(price: float, file_size_mb: float | None) -> float | None:
    """Current price per MB (plan 6.5); None without a file size."""
    if file_size_mb is None or file_size_mb <= 0:
        return None
    return price / file_size_mb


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


def cheapest_roll_scan(lab: Lab, film_format: str, process: str) -> tuple[RollScan, float] | None:
    """Lowest current per-roll price for the job (plan 6.5)."""
    return _extreme_roll_scan(lab, film_format, process, maxima=False)


def best_roll_scan(lab: Lab, film_format: str, process: str) -> tuple[RollScan, float] | None:
    """Highest current per-roll price for the job (plan 6.5)."""
    return _extreme_roll_scan(lab, film_format, process, maxima=True)


def _extreme_roll_scan(
    lab: Lab, film_format: str, process: str, *, maxima: bool
) -> tuple[RollScan, float] | None:
    candidates = [
        (scan, price)
        for scan in roll_scans_for(lab, film_format, process)
        if (price := scan_price_for(scan)) is not None
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda c: c[1]) if maxima else min(candidates, key=lambda c: c[1])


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
        # Highest size class the lab offers (then the larger pixel count
        # or file size); price only breaks ties (plan 2.1). Options with
        # no size information are never best if a sized option exists.
        sized: list[tuple[str, float, Quote]] = []
        for q in candidates:
            res = q.resolution
            if res is not None and res.size_class is not None:
                sized.append((res.size_class, res.megapixels, q))
        if sized:
            top_rank = max(CLASS_RANK[cls] for cls, _, _ in sized)
            top_pool = [(mp, q) for cls, mp, q in sized if CLASS_RANK[cls] == top_rank]
            largest = max(mp for mp, _ in top_pool)
            pool = [q for mp, q in top_pool if mp == largest]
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
    pixels: tuple[int, int] | None,
    file_size_mb: float | None,
    bit_depth: int | None,
    file_type: str | None,
    film_format: str,
) -> dict[str, object]:
    """Everything the scan resolution guide shows for one input set."""
    mp = megapixels(
        pixels=pixels, file_size_mb=file_size_mb, bit_depth=bit_depth, file_type=file_type
    )
    if mp is None:
        return {"megapixels": None, "estimated": None, "size_class": None}
    value, estimated = mp
    resolved_pixels = pixels
    if resolved_pixels is None and file_size_mb is not None:
        # Back out a square pixel count from the estimate for print sizes.
        depth = bit_depth if bit_depth is not None else (48 if file_type == "tiff" else 24)
        total_px = file_size_mb * 8_000_000 / depth
        side = int(total_px**0.5)
        resolved_pixels = (side, side)
    report: dict[str, object] = {
        "megapixels": value,
        "estimated": estimated,
        "size_class": size_class(value, film_format),
        "pixels": resolved_pixels,
    }
    if resolved_pixels is not None:
        for dpi in (300, 200):
            width_in, height_in = print_at_dpi(resolved_pixels, dpi)
            report[f"print_{dpi}dpi"] = {
                "inches": (round(width_in, 1), round(height_in, 1)),
                "standard": largest_standard_print(resolved_pixels, dpi),
            }
    return report
