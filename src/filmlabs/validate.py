"""Schema and cross-file validation of data/ (plan section 7).

Errors block the merge (7.1); warnings are shown in the pull request
and don't block (7.2). Every message names the file it came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlparse

import phonenumbers
import yaml
from pydantic import ValidationError

from . import derive
from .opening_hours import is_valid_opening_hours
from .schema import (
    City,
    EquipmentEntry,
    Lab,
    PriceReading,
    ResolutionSpec,
    RollScan,
    ScanVariant,
    ShorthandError,
    expand_lab,
    slugify,
)

ONE_YEAR = timedelta(days=365)
SIX_MONTHS = timedelta(days=183)

# Concrete 120 frame sizes; "all" in a variant expands to these (plan 6.2).
CONCRETE_FRAME_SIZES = ("645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17")

_YELP_OR_INSTAGRAM = re.compile(r"^https?://(www\.)?(yelp\.com|instagram\.com)/", re.I)


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, context: str, message: str) -> None:
        self.errors.append(f"{context}: {message}")

    def warn(self, context: str, message: str) -> None:
        self.warnings.append(f"{context}: {message}")


def _load_yaml(path: Path) -> object:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


def _url_problem(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return "unparseable URL"
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "must be an absolute http(s) URL"
    return None


def _phone_problem(number: str, region: str) -> str | None:
    if not number.startswith("+"):
        return "must be stored in international (+E.164) format"
    try:
        parsed = phonenumbers.parse(number, region)
    except phonenumbers.NumberParseException:
        return "not a parseable phone number"
    if not phonenumbers.is_valid_number(parsed):
        return "not a valid phone number"
    if not phonenumbers.is_valid_number_for_region(parsed, region):
        return f"not a valid {region} phone number"
    canonical = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    if canonical != number:
        return f"must be stored in canonical E.164 format ({canonical})"
    return None


def _iter_reading_lists(lab: Lab) -> list[tuple[str, list[PriceReading]]]:
    """Every price-reading list in a lab, with a human-readable context."""
    lists: list[tuple[str, list[PriceReading]]] = []
    for dev in lab.developing:
        lists.append((f"developing {dev.format} {dev.process}", dev.price))
    for scan in lab.roll_scans:
        if scan.price:
            lists.append((f"scan {scan.label!r}", scan.price))
        for i, variant in enumerate(scan.variants or []):
            lists.append((f"scan {scan.label!r} variant {i}", variant.price))
        for add_on in scan.add_ons or []:
            lists.append((f"scan {scan.label!r} add-on {add_on.label!r}", add_on.price))
    for special in lab.specialty_scans:
        for i, special_variant in enumerate(special.variants):
            if special_variant.price:
                lists.append((f"specialty {special.label!r} variant {i}", special_variant.price))
    if lab.sheet_film and lab.sheet_film.price_per_sheet:
        lists.append(("sheet film per sheet", lab.sheet_film.price_per_sheet))
    return lists


def _check_readings(readings: list[PriceReading], ctx: str, report: Report) -> None:
    """Order, dating and freshness rules for one price-reading list."""
    for older, newer in pairwise(readings):
        if older.date == newer.date:
            report.error(ctx, f"two price readings share the date {newer.date}")
        elif older.date < newer.date:
            report.error(ctx, f"price readings are not newest-first at {newer.date}")
    current = derive.current_price(readings)
    if current.kind == "from":
        report.warn(ctx, "current price is a minimum (kind: from); exact price unknown")
    if current.source.type == "website" and current.source.url:
        if (problem := _url_problem(current.source.url)) is not None:
            report.error(ctx, f"source url {problem}")
        if date.today() - current.date > ONE_YEAR:
            report.warn(ctx, f"website-sourced price is older than 12 months ({current.date})")
    change = derive.price_change(readings)
    previous = derive.previous_price(readings)
    if (
        change is not None
        and previous is not None
        and previous.amount > 0
        and abs(change) / previous.amount > 0.30
    ):
        report.warn(
            ctx,
            f"price changed by {change:+.2f} ({change / previous.amount:+.0%}) "
            f"from {previous.date} to {current.date}",
        )


# Phase 2b step 2 landed the new menu-modelling checks (6.6, 7.1) as
# warnings; step 3 (data cleanup) flips them to errors once every lab
# file is merged. Plan decision 2026-12-08.
MENU_CHECKS_ARE_ERRORS = True


def _flag_menu_check(report: Report, ctx: str, message: str) -> None:
    if MENU_CHECKS_ARE_ERRORS:
        report.error(ctx, message)
    else:
        report.warn(ctx, message)


def _expanded_sizes(variant: ScanVariant) -> set[str]:
    """A variant's frame sizes with "all" expanded to the concrete list."""
    sizes: set[str] = set()
    for size in variant.frame_sizes:
        if size == "all":
            sizes.update(CONCRETE_FRAME_SIZES)
        else:
            sizes.add(size)
    return sizes


def _check_variants(scan: RollScan, ctx: str, report: Report) -> None:
    """6.2/7.1 variant rules: subset values, exactly one match."""
    for i, variant in enumerate(scan.variants or []):
        if variant.formats is not None:
            stray: list[str] = [f for f in variant.formats if f not in scan.formats]
            if stray:
                _flag_menu_check(
                    report,
                    ctx,
                    f"scan {scan.label!r} variant {i}: formats {stray} are not among "
                    f"the option's {list(scan.formats)}",
                )
        if variant.processes is not None:
            stray_processes: list[str] = [p for p in variant.processes if p not in scan.processes]
            if stray_processes:
                _flag_menu_check(
                    report,
                    ctx,
                    f"scan {scan.label!r} variant {i}: processes {stray_processes} are "
                    f"not among the option's {list(scan.processes)}",
                )
    matches: dict[tuple[str, str, str], list[int]] = {}
    for i, variant in enumerate(scan.variants or []):
        formats: list[str] = list(variant.formats if variant.formats is not None else scan.formats)
        processes: list[str] = list(
            variant.processes if variant.processes is not None else scan.processes
        )
        for film_format in formats:
            for process in processes:
                for size in _expanded_sizes(variant):
                    matches.setdefault((film_format, process, size), []).append(i)
    for (film_format, process, size), variant_ids in sorted(matches.items()):
        if len(variant_ids) > 1:
            _flag_menu_check(
                report,
                ctx,
                f"scan {scan.label!r}: {film_format} {process} {size} is matched by "
                f"variants {variant_ids}",
            )
    # Every format x process the option lists must be covered by some
    # variant; frame sizes may legitimately differ per variant.
    for film_format in scan.formats:
        for process in scan.processes:
            if not any(
                (v.formats is None or film_format in v.formats)
                and (v.processes is None or process in v.processes)
                for v in scan.variants or []
            ):
                _flag_menu_check(
                    report,
                    ctx,
                    f"scan {scan.label!r}: {film_format} {process} is matched by no variant",
                )


def _size_signature(scan: RollScan) -> tuple[object, ...]:
    """The published size of an option, for the split-option check."""
    signatures: list[tuple[object, ...]] = []
    for spec in [scan.resolution, *(v.resolution for v in scan.variants or [])]:
        if spec is not None:
            signatures.append(
                (
                    spec.pixels,
                    spec.megapixels,
                    spec.short_side_px,
                    spec.long_side_px,
                    spec.dpi,
                    spec.file_size_mb,
                )
            )
    file_size = scan.resolution.file_size_mb if scan.resolution else None
    return (scan.file_type, scan.bit_depth, file_size, tuple(sorted(signatures, key=str)))


def _check_split_options(lab: Lab, ctx: str, report: Report) -> None:
    """7.2: one product probably split into two options (6.6 rule 2).

    Only compares options with published sizes: two scans that publish
    no size at all are not evidence of "the same file size".
    """
    for a, b in [(a, b) for i, a in enumerate(lab.roll_scans) for b in lab.roll_scans[i + 1 :]]:
        if a.includes_dev != b.includes_dev or _size_signature(a) != _size_signature(b):
            continue
        if not _resolution_measures(a):
            continue  # no published size: not evidence of "the same size"
        shared = sorted(set(a.formats) & set(b.formats))
        shared_processes = sorted(set(a.processes) & set(b.processes))
        if not shared or not shared_processes:
            continue
        report.warn(
            ctx,
            f"scans {a.label!r} and {b.label!r} cover the same formats and processes "
            f"with the same includes_dev and size — probably one product split in two "
            f"(6.6 rule 2)",
        )


def _renamed_option(old: RollScan, new: RollScan) -> bool:
    """True when every product of `old` (its variants, or the whole
    option when it has none) appears in `new` at the same format/process
    coverage with the same amount in `new`'s *past* readings. Matching
    only today's prices would fire on any two products that happen to
    cost the same; the rename evidence is the old price living on in the
    new option's history."""

    def price_sets(
        scan: RollScan,
    ) -> dict[tuple[tuple[str, ...], tuple[str, ...]], tuple[set[float], set[float]]]:
        # Per format/process coverage: what the option charges now, and
        # what its earlier readings charged.
        prices: dict[tuple[tuple[str, ...], tuple[str, ...]], tuple[set[float], set[float]]] = {}
        for v in scan.variants or [ScanVariant(price=scan.price or [])]:
            key = (
                tuple(sorted(v.formats or scan.formats)),
                tuple(sorted(v.processes or scan.processes)),
            )
            current, past = prices.setdefault(key, (set(), set()))
            if v.price:
                current.add(v.price[0].amount)
                past.update(r.amount for r in v.price[1:])
        return prices

    old_prices = price_sets(old)
    if not any(current for current, _ in old_prices.values()):
        return False
    new_prices = price_sets(new)
    for key, (current, _) in old_prices.items():
        if not current <= new_prices.get(key, (set(), set()))[1]:
            return False
    return True


def _check_renamed_options(lab: Lab, ctx: str, report: Report) -> None:
    """6.6 rule 2: an option whose products all appear in another
    option's price history is probably that option under its old name;
    keeping both doubles every job in the compare (the B&H ingest of
    2026-12 kept Low/Medium/High next to their renames
    Moderate/Large/Grand)."""
    for i, a in enumerate(lab.roll_scans):
        for b in lab.roll_scans[i + 1 :]:
            a_old = _renamed_option(a, b)
            if a_old or _renamed_option(b, a):
                old, new = (a, b) if a_old else (b, a)
                report.warn(
                    ctx,
                    f"scan {old.label!r} looks like an earlier price list of "
                    f"{new.label!r}: same products at prices found in "
                    f"{new.label!r}'s history — probably a rename, keep one "
                    f"option (6.6 rule 2)",
                )


def _check_bundle_developing(lab: Lab, ctx: str, report: Report) -> None:
    """7.2: a bundle for a format/process the lab has no developing entry for."""
    if not lab.developing:
        return
    dev_pairs = {(d.format, d.process) for d in lab.developing}
    for scan in lab.roll_scans:
        if scan.includes_dev is not True:
            continue
        missing = [(f, p) for f in scan.formats for p in scan.processes if (f, p) not in dev_pairs]
        if missing:
            report.warn(
                ctx,
                f"bundle {scan.label!r} covers {missing} but the lab has no developing "
                f"entry for them (6.6 rule 3)",
            )


def _resolution_measures(scan: RollScan) -> bool:
    """Does the option (or any variant) record a measurable size?"""
    specs = [scan.resolution] + [v.resolution for v in scan.variants or []]
    for spec in specs:
        if spec is not None and (
            spec.pixels is not None
            or spec.megapixels is not None
            or spec.short_side_px is not None
            or spec.long_side_px is not None
            or spec.dpi is not None
            or spec.file_size_mb is not None
        ):
            return True
    return False


_SIZE_TOKEN = re.compile(
    r"\d{3,5}\s*[x\u00d7]\s*\d{3,5}"  # pixel dimensions
    r"|\d+(?:\.\d+)?\s*(?:MP|MB)"
    r"|\d+\s*DPI"
    r"|\d+\s*px"
    r"|\b\dK\b",  # "2K", "4K"
    re.IGNORECASE,
)

# 7.1 makes an unrecorded label size an error; the warning stood until
# the Phase 2c data sweep (step 4) recorded every label size.
LABEL_SIZE_CHECKS_ARE_ERRORS = True


def _check_label_size(scan: RollScan, ctx: str, report: Report) -> None:
    """6.6 rule 5: a label may hold a size only when `resolution` records
    it (a measure, or `not_published` mentioning it)."""
    tokens = _SIZE_TOKEN.findall(scan.label)
    if not tokens or _resolution_measures(scan):
        return
    notes = [scan.resolution.not_published if scan.resolution else None]
    notes += [v.resolution.not_published for v in scan.variants or [] if v.resolution]
    haystack = " ".join(n for n in notes if n).lower()
    missing = [t for t in tokens if t.lower() not in haystack]
    if not missing:
        return
    message = (
        f"scan {scan.label!r}: label names a size ({', '.join(missing)}) that "
        f"resolution does not record (6.6 rule 5)"
    )
    if LABEL_SIZE_CHECKS_ARE_ERRORS:
        report.error(ctx, message)
    else:
        report.warn(ctx, message)


def _check_sample_file(scan: RollScan, ctx: str, report: Report) -> None:
    """7.2: a sample_file size differs by more than 10% from the
    published size of the same option."""
    specs: list[tuple[str, ResolutionSpec]] = []
    if scan.resolution is not None:
        specs.append(("the option", scan.resolution))
    for i, variant in enumerate(scan.variants or []):
        if variant.resolution is not None:
            specs.append((f"variant {i}", variant.resolution))
    for name, spec in specs:
        if spec.source is None or spec.source.type != "sample_file" or spec.pixels is None:
            continue
        mp = spec.pixels[0] * spec.pixels[1] / 1e6
        for other_name, other in specs:
            if other is spec or other.pixels is None:
                continue
            if other.source is not None and other.source.type == "sample_file":
                continue
            other_mp = other.pixels[0] * other.pixels[1] / 1e6
            if other_mp > 0 and abs(mp - other_mp) / other_mp > 0.10:
                report.warn(
                    ctx,
                    f"sample_file size of {scan.label!r} ({name}) differs by more than "
                    f"10% from the published size ({other_name})",
                )


def _check_same_pixels_measures(lab: Lab, ctx: str, report: Report) -> None:
    """7.2: options at one lab with the same pixel dimensions but a
    different largest print or detail level for the same format."""
    for film_format in ("35mm", "120"):
        measures: dict[tuple[int, int], set[tuple[object, object]]] = {}
        for scan in lab.roll_scans:
            if film_format not in scan.formats or scan.billing != "per_roll":
                continue
            resolution = derive.resolution_for(scan, film_format)
            if resolution.confidence == derive.EXACT and resolution.pixels is not None:
                measures.setdefault(resolution.pixels, set()).add(
                    (resolution.print_size, resolution.detail)
                )
        for pixels, found in sorted(measures.items()):
            if len(found) > 1:
                report.warn(
                    ctx,
                    f"{film_format} scans with the same {pixels[0]}x{pixels[1]} px "
                    f"have different largest prints or detail levels {sorted(found)}",
                )


def _check_roll_scans(lab: Lab, ctx: str, report: Report) -> None:
    unknown_dev: list[str] = []
    not_published: list[str] = []
    seen_labels: dict[str, int] = {}
    for scan in lab.roll_scans:
        if scan.includes_dev == "unknown":
            unknown_dev.append(scan.label)
        if scan.label in seen_labels:
            _flag_menu_check(
                report,
                ctx,
                f"two roll-scan options with the label {scan.label!r} "
                f"(also option {seen_labels[scan.label]}; 6.6 rule 2)",
            )
        else:
            seen_labels[scan.label] = len(seen_labels)
        # Variant overlap is checked per format x process x frame size in
        # _check_variants (plan 7.1 "more generally"); a bare frame-size
        # check would false-positive on variants that narrow formats or
        # processes instead.
        if scan.variants is not None:
            _check_variants(scan, ctx, report)
        _check_label_size(scan, ctx, report)
        _check_sample_file(scan, ctx, report)
        # 7.1: every roll scan needs a resolution on the option or on
        # every variant (flipped to an error by the Phase 2c sweep).
        # not_published counts as recorded, with its own warning.
        if _resolution_measures(scan):
            pass
        elif scan.resolution is not None or any(
            v.resolution is not None for v in scan.variants or []
        ):
            not_published.append(scan.label)
        else:
            report.error(
                ctx,
                f"scan {scan.label!r} has no resolution (on the option or on "
                f"every variant; plan 7.1)",
            )
        # 7.2: D3 bytes-per-pixel outside both bands; same pixels,
        # different class.
        for film_format in scan.formats:
            resolution = derive.resolution_for(scan, film_format)
            if resolution.depth_warning is not None:
                report.warn(ctx, f"scan {scan.label!r} ({film_format}): {resolution.depth_warning}")
    if unknown_dev:
        report.warn(ctx, f"includes_dev unknown for scans: {', '.join(unknown_dev)}")
    if not_published:
        report.warn(
            ctx,
            f"size not published for scans: {', '.join(not_published)} (6.5.2 S8)",
        )
    _check_split_options(lab, ctx, report)
    _check_renamed_options(lab, ctx, report)
    _check_bundle_developing(lab, ctx, report)
    _check_same_pixels_measures(lab, ctx, report)
    # An option that prints larger must not cost less than one that
    # prints smaller (7.2). Compared only within the same process and
    # file type: megapixels estimated from file size shift with bit
    # depth (a 25 MB 48-bit TIFF is ~4 MP, a 25 MB JPEG ~8 MP), and
    # process premiums (E-6 costs more everywhere) are not pricing
    # anomalies. Print size, lower reading (6.5.3), stands in for MP.
    inversions: set[tuple[str, str]] = set()
    for film_format in ("35mm", "120"):
        priced: list[tuple[int, tuple[int, int], float, str, str | None, str]] = []
        for scan in lab.roll_scans:
            if film_format not in scan.formats or scan.billing != "per_roll":
                continue
            resolution = derive.resolution_for(scan, film_format)
            price = derive.scan_price_for(scan)
            if resolution is not None and resolution.print_size is not None and price is not None:
                for process in scan.processes:
                    priced.append(
                        (
                            derive.PRINT_ORDER[resolution.print_size],
                            resolution.print_size,
                            price,
                            scan.label,
                            scan.file_type,
                            process,
                        )
                    )
        for a, b in [(a, b) for i, a in enumerate(priced) for b in priced[i + 1 :]]:
            order_a, print_a, price_a, label_a, type_a, proc_a = a
            order_b, print_b, price_b, label_b, type_b, proc_b = b
            if type_a != type_b or proc_a != proc_b:
                continue
            if order_a > order_b and price_a < price_b:
                inversions.add(
                    (
                        f"{label_a!r} (prints to {derive.PRINT_LABEL[print_a]})",
                        f"{label_b!r} (prints to {derive.PRINT_LABEL[print_b]})",
                    )
                )
            elif order_b > order_a and price_b < price_a:
                inversions.add(
                    (
                        f"{label_b!r} (prints to {derive.PRINT_LABEL[print_b]})",
                        f"{label_a!r} (prints to {derive.PRINT_LABEL[print_a]})",
                    )
                )
    for higher, lower in sorted(inversions):
        report.warn(ctx, f"scan {higher} costs less than {lower}")


def _check_lab(
    lab: Lab, slug: str, city: City, equipment: dict[str, EquipmentEntry], report: Report
) -> None:
    if slug != slugify(lab.name):
        report.error(
            f"labs/{slug}.yaml", f"file name does not match lab slug {slugify(lab.name)!r}"
        )
    if lab.website:
        if problem := _url_problem(lab.website):
            report.error(f"labs/{slug}.yaml", f"website {problem}")
        elif _YELP_OR_INSTAGRAM.match(lab.website):
            report.warn(
                f"labs/{slug}.yaml",
                "website points to Yelp or Instagram instead of the lab's own site",
            )
    for entry_id in lab.processing_equipment:
        if entry_id not in equipment:
            report.error(f"labs/{slug}.yaml", f"unknown processing_equipment id {entry_id!r}")
    for scan in lab.roll_scans:
        if scan.scanner and scan.scanner not in equipment:
            report.error(f"labs/{slug}.yaml", f"unknown scanner id {scan.scanner!r}")
    for special in lab.specialty_scans:
        if special.scanner and special.scanner not in equipment:
            report.error(f"labs/{slug}.yaml", f"unknown scanner id {special.scanner!r}")
        elif special.scanner and special.type in _SCANNER_TYPES:
            machine = equipment[special.scanner]
            if machine.kind != "scanner" or machine.category != special.type:
                report.error(
                    f"labs/{slug}.yaml",
                    f"scanner {special.scanner!r} is a {machine.category} machine, "
                    f"but the scan type is {special.type!r}",
                )

    for i, location in enumerate(lab.locations):
        loc_ctx = f"labs/{slug}.yaml location {i}"
        if location.area not in city.areas:
            report.error(loc_ctx, f"area {location.area!r} is not one of {city.areas}")
        if not re.search(city.postal_pattern, location.address):
            report.error(
                loc_ctx,
                f"address must include a postal code matching {city.postal_pattern!r}:"
                f" {location.address!r}",
            )
        if location.lat is None or location.lng is None:
            report.warn(loc_ctx, "no coordinates (geocoding pending)")
        elif not (
            city.bounds[0][0] <= location.lat <= city.bounds[1][0]
            and city.bounds[0][1] <= location.lng <= city.bounds[1][1]
        ):
            report.error(
                loc_ctx, f"coordinates ({location.lat}, {location.lng}) outside city bounds"
            )
        if location.phone and (problem := _phone_problem(location.phone, city.phone_region)):
            report.error(loc_ctx, f"phone {problem}")
        if location.hours:
            if not is_valid_opening_hours(location.hours):
                report.error(loc_ctx, f"hours not valid opening_hours syntax: {location.hours!r}")
            assert location.hours_verified is not None  # guaranteed by the schema
            if location.hours_verified > date.today():
                report.error(
                    loc_ctx, f"hours_verified date {location.hours_verified} is in the future"
                )
            elif date.today() - location.hours_verified > SIX_MONTHS:
                report.warn(
                    loc_ctx, f"hours_verified is older than 6 months ({location.hours_verified})"
                )

    for readings_ctx, readings in _iter_reading_lists(lab):
        _check_readings(readings, f"labs/{slug}.yaml {readings_ctx}", report)
    _check_roll_scans(lab, f"labs/{slug}.yaml", report)


def _city_path(data_dir: Path) -> Path | None:
    """city.yaml sits next to data/ (plan 5); data_dir/city.yaml overrides."""
    for candidate in (data_dir / "city.yaml", data_dir.parent / "city.yaml"):
        if candidate.is_file():
            return candidate
    return None


def _load_city(data_dir: Path, report: Report) -> City | None:
    path = _city_path(data_dir)
    if path is None:
        report.error("city.yaml", f"missing city.yaml next to {data_dir}")
        return None
    try:
        raw = _load_yaml(path)
        return City.model_validate(raw)
    except ValidationError as exc:
        report.error("city.yaml", _format_validation_error(exc))
    except yaml.YAMLError as exc:
        report.error("city.yaml", f"invalid YAML: {exc}")
    return None


def _load_equipment(data_dir: Path, report: Report) -> dict[str, EquipmentEntry]:
    path = data_dir / "equipment.yaml"
    equipment: dict[str, EquipmentEntry] = {}
    if not path.is_file():
        report.warn("equipment.yaml", "missing equipment.yaml; scanner references will fail")
        return equipment
    try:
        loaded = _load_yaml(path)
        if not isinstance(loaded, list):
            report.error("equipment.yaml", "top level must be a list")
            return equipment
        entries = [EquipmentEntry.model_validate(item) for item in loaded]
    except ValidationError as exc:
        report.error("equipment.yaml", _format_validation_error(exc))
        return equipment
    except yaml.YAMLError as exc:
        report.error("equipment.yaml", f"invalid YAML: {exc}")
        return equipment
    for entry in entries:
        if entry.id in equipment:
            report.error("equipment.yaml", f"duplicate equipment id {entry.id!r}")
        equipment[entry.id] = entry
    return equipment


def _load_labs(
    labs_dir: Path, city: City, equipment: dict[str, EquipmentEntry], report: Report
) -> list[tuple[str, Lab]]:
    if not labs_dir.is_dir():
        report.warn(str(labs_dir), "no lab directory; nothing to validate")
        return []
    lab_files = sorted(labs_dir.glob("*.yaml"))
    if not lab_files:
        report.warn(str(labs_dir), "no lab files")
        return []
    labs: list[tuple[str, Lab]] = []
    for path in lab_files:
        slug = path.stem
        try:
            raw = _load_yaml(path)
            if not isinstance(raw, dict):
                report.error(str(path), "top level must be a mapping")
                continue
            expanded = expand_lab(raw)
            lab = Lab.model_validate(expanded)
        except ShorthandError as exc:
            report.error(str(path), str(exc))
            continue
        except ValidationError as exc:
            report.error(str(path), _format_validation_error(exc))
            continue
        except yaml.YAMLError as exc:
            report.error(str(path), f"invalid YAML: {exc}")
            continue
        _check_lab(lab, slug, city, equipment, report)
        labs.append((slug, lab))
    _warn_ambiguous_scanner_types(labs, equipment, report)
    return labs


# SpecialtyType values that are machine categories (schema.py); "rental"
# and "other" are services, and a machine named on them is extra info.
_SCANNER_TYPES = ("drum", "virtual-drum", "flatbed", "camera")


def _warn_ambiguous_scanner_types(
    labs: list[tuple[str, Lab]], equipment: dict[str, EquipmentEntry], report: Report
) -> None:
    """Deriving the machine from a scan's type (equipment page) only works
    while the type's category has one machine; warn once per category the
    day it gains a second, so those labs get named machines."""
    by_category: dict[str, list[str]] = {}
    for entry in equipment.values():
        if entry.kind == "scanner":
            by_category.setdefault(entry.category, []).append(entry.id)
    unnamed: dict[str, int] = {}
    for _, lab in labs:
        for special in lab.specialty_scans:
            if special.scanner is None and special.type in by_category:
                unnamed[special.type] = unnamed.get(special.type, 0) + 1
    for category in sorted(unnamed):
        machines = sorted(by_category[category])
        if len(machines) > 1:
            report.warn(
                "labs/",
                f"{unnamed[category]} specialty scans name no {category} machine, but "
                f"{category} now has {len(machines)} machines ({', '.join(machines)}); "
                "name the machine on those scans",
            )


def _check_duplicates(labs: list[tuple[str, Lab]], report: Report) -> None:
    seen_names: dict[str, str] = {}
    for slug, lab in labs:
        key = lab.name.strip().lower()
        if key in seen_names:
            report.error(f"labs/{slug}.yaml", f"duplicate lab name (also in {seen_names[key]})")
        seen_names[key] = slug


def validate_all(data_dir: Path) -> Report:
    """Validate city.yaml, equipment.yaml and every lab file; report."""
    report = Report()
    city = _load_city(data_dir, report)
    equipment = _load_equipment(data_dir, report)
    if city is not None:
        labs = _load_labs(data_dir / "labs", city, equipment, report)
        _check_duplicates(labs, report)
    return report
