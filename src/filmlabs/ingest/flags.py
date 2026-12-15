# Flags (plan 8.2 step 3): plain-code checks on a drafted change, on top
# of the section 7 validation. Flags drive the `needs-follow-up` label;
# validation warnings ride along in the pull request body.

from __future__ import annotations

import difflib
import math
from collections.abc import Callable
from dataclasses import dataclass, field

from ..schema import City, Lab
from .submission import Submission

FetchFn = Callable[[str], str | None]  # url -> page text, None on failure
GeocodeFn = Callable[[str], tuple[float, float] | None]  # address -> coords

_CURRENCY_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£"}
_DUPLICATE_NAME_RATIO = 0.85
_DUPLICATE_METERS = 150.0


@dataclass
class Flags:
    flags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # validation warnings, PR body only

    @property
    def needs_follow_up(self) -> bool:
        return bool(self.flags)


def _meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    dy = (lat2 - lat1) * 111_320.0
    dx = math.cos(math.radians((lat1 + lat2) / 2)) * (lng2 - lng1) * 111_320.0
    return math.hypot(dx, dy)


def _similar(a: str, b: str) -> bool:
    def norm(s: str) -> str:
        return " ".join("".join(c for c in s.lower() if c.isalnum()).split())

    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= _DUPLICATE_NAME_RATIO


def _check_source_url(sub: Submission, fetch: FetchFn, city: City, flags: Flags) -> None:
    if sub.source != "website" or not sub.source_url:
        return
    text = fetch(sub.source_url)
    if text is None:
        flags.flags.append(f"source URL broken or unreachable: {sub.source_url}")
        return
    symbol = _CURRENCY_SYMBOL.get(city.currency)
    if symbol and symbol not in text:
        flags.flags.append(f"source URL does not mention a price ({city.currency} {symbol})")


def _check_geocode_and_duplicates(
    sub: Submission, lab: Lab, labs: list[tuple[str, Lab]], geocode: GeocodeFn, flags: Flags
) -> None:
    if sub.kind != "new":
        return
    address = lab.locations[0].address
    coords = geocode(address)
    if coords is None:
        flags.flags.append(f"new lab address could not be geocoded: {address}")
    else:
        lab.locations[0].lat, lab.locations[0].lng = coords
    for slug, other in labs:
        if _similar(sub.display_name, other.name):
            flags.flags.append(f"new lab may duplicate existing lab {slug} (similar name)")
            break
        for location in other.locations:
            if (
                coords
                and location.lat is not None
                and location.lng is not None
                and _meters(*coords, location.lat, location.lng) < _DUPLICATE_METERS
            ):
                flags.flags.append(f"new lab may duplicate existing lab {slug} (same address)")
                break


def _check_lab_staff(sub: Submission, flags: Flags) -> None:
    if sub.source == "lab_staff":
        flags.flags.append("source is lab staff; needs a light check against the lab's site")


def _check_email(sub: Submission, flags: Flags) -> None:
    if sub.email_required and not sub.email:
        flags.flags.append("no submitter email; contact through Tally may be impossible")


def _published_pixels(lab: Lab, label: str) -> list[tuple[int, int]]:
    """Pixel sizes the lab publishes for the option, option level or variants."""
    out: list[tuple[int, int]] = []
    for scan in lab.roll_scans:
        if scan.label.lower() != label.lower():
            continue
        if scan.resolution is not None and scan.resolution.pixels is not None:
            out.append(scan.resolution.pixels)
        for variant in scan.variants or []:
            if variant.resolution is not None and variant.resolution.pixels is not None:
                out.append(variant.resolution.pixels)
    return out


def _check_sample(sub: Submission, lab: Lab, flags: Flags) -> None:
    sample = sub.sample
    if sample is None:
        return
    label = sample.option_label
    if not label:
        flags.flags.append("sample file without the option it belongs to")
        return
    published = _published_pixels(lab, label)
    if not published:
        flags.flags.append(f"sample file's option {label!r} not found in the lab file")
        return
    if sample.pixels is None:
        return
    sample_mp = sample.pixels[0] * sample.pixels[1]
    if all(abs(sample_mp - pub[0] * pub[1]) / (pub[0] * pub[1]) > 0.10 for pub in published):
        flags.flags.append(
            f"sample file size differs by more than 10% from the published size "
            f"of {label!r} ({sample.pixels[0]}x{sample.pixels[1]} vs "
            f"{', '.join(f'{w}x{h}' for w, h in published)})"
        )


def compute_flags(
    sub: Submission,
    lab: Lab | None,  # the drafted lab, parsed; None when it does not validate
    unclear: list[str],  # the draft's own "the submission is unclear about this" list
    labs: list[tuple[str, Lab]],
    city: City,
    fetch: FetchFn,
    geocode: GeocodeFn,
) -> Flags:
    flags = Flags()
    if lab is not None:
        _check_source_url(sub, fetch, city, flags)
        _check_geocode_and_duplicates(sub, lab, labs, geocode, flags)
        _check_lab_staff(sub, flags)
        _check_email(sub, flags)
        _check_sample(sub, lab, flags)
    flags.flags.extend(f"unclear: {item}" for item in unclear)
    return flags
