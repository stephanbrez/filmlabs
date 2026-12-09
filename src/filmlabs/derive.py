"""Calculated values, never stored (plan section 6.5).

Everything here is derived from validated lab data; nothing in this
module is persisted to YAML. The scan resolution calculator (plan 2.3)
is built on the same functions, so its outputs are testable in Python
before the site ports them to TypeScript.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .schema import Lab, PriceReading, RollScan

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


def resolution_for(
    scan: RollScan, film_format: str, frame_size: str | None = None
) -> Resolution | None:
    """Resolution for a scan option in one film format, or None.

    ``frame_size`` selects a variant's published pixel dimensions when
    the lab publishes them per frame size (plan 6.2); without it the
    option-level file size or smallest variant is used.
    """
    variant_pixels = [v.pixels for v in (scan.variants or []) if v.pixels is not None]
    if frame_size is not None:
        for variant in scan.variants or []:
            if variant.pixels is not None and (
                frame_size in variant.frame_sizes or "all" in variant.frame_sizes
            ):
                width, height = variant.pixels
                return Resolution(
                    megapixels=width * height / 1_000_000,
                    estimated=False,
                    pixels=variant.pixels,
                    size_class=size_class(width * height / 1_000_000, film_format),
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


def scan_price_for(scan: RollScan, frame_size: str | None = None) -> float | None:
    """Current price for one frame size, or the cheapest across variants.

    ``frame_size=None`` means "any": the minimum current price across
    variants. Option-level prices apply to all frame sizes.
    """
    if scan.price:
        return current_price(scan.price).amount
    matches: list[float] = []
    for variant in scan.variants or []:
        if frame_size is None or frame_size in variant.frame_sizes or "all" in variant.frame_sizes:
            matches.append(current_price(variant.price).amount)
    return min(matches) if matches else None


def scan_price_range(scan: RollScan) -> tuple[float, float] | None:
    """(min, max) current price across variants, for "$15-22" display."""
    if scan.price:
        value = current_price(scan.price).amount
        return value, value
    values = [current_price(v.price).amount for v in (scan.variants or [])]
    return (min(values), max(values)) if values else None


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
