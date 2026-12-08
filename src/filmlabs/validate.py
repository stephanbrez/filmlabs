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
    ShorthandError,
    expand_lab,
    slugify,
)

ONE_YEAR = timedelta(days=365)
SIX_MONTHS = timedelta(days=183)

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


def _check_roll_scans(lab: Lab, ctx: str, report: Report) -> None:
    unknown_dev: list[str] = []
    no_size: list[str] = []
    for scan in lab.roll_scans:
        if scan.includes_dev == "unknown":
            unknown_dev.append(scan.label)
        seen_frames: dict[str, str] = {}
        for i, variant in enumerate(scan.variants or []):
            for frame in variant.frame_sizes:
                if frame in seen_frames:
                    report.error(
                        ctx,
                        f"scan {scan.label!r}: frame size {frame} appears in two variants "
                        f"({seen_frames[frame]} and {i})",
                    )
                seen_frames[frame] = str(i)
        if not any(derive.resolution_for(scan, f) for f in scan.formats):
            no_size.append(scan.label)
    if unknown_dev:
        report.warn(ctx, f"includes_dev unknown for scans: {', '.join(unknown_dev)}")
    if no_size:
        report.warn(ctx, f"no size information for scans: {', '.join(no_size)}")
    # A higher size class must not cost less than a lower one (7.2).
    # Compared only within the same process and file type: megapixels
    # estimated from file size shift with bit depth (a 25 MB 48-bit TIFF
    # is ~4 MP, a 25 MB JPEG ~8 MP), and process premiums (E-6 costs more
    # everywhere) are not pricing anomalies.
    inversions: set[tuple[str, str]] = set()
    for film_format in ("35mm", "120"):
        priced: list[tuple[str, float, str, str | None, str]] = []
        for scan in lab.roll_scans:
            if film_format not in scan.formats or scan.billing != "per_roll":
                continue
            resolution = derive.resolution_for(scan, film_format)
            price = derive.scan_price_for(scan)
            if resolution is not None and resolution.size_class and price is not None:
                for process in scan.processes:
                    priced.append(
                        (resolution.size_class, price, scan.label, scan.file_type, process)
                    )
        for a, b in [(a, b) for i, a in enumerate(priced) for b in priced[i + 1 :]]:
            class_a, price_a, label_a, type_a, proc_a = a
            class_b, price_b, label_b, type_b, proc_b = b
            if type_a != type_b or proc_a != proc_b:
                continue
            rank_a, rank_b = derive.CLASS_RANK[class_a], derive.CLASS_RANK[class_b]
            if rank_a > rank_b and price_a < price_b:
                inversions.add((f"{label_a!r} ({class_a})", f"{label_b!r} ({class_b})"))
            elif rank_b > rank_a and price_b < price_a:
                inversions.add((f"{label_b!r} ({class_b})", f"{label_a!r} ({class_a})"))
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

    for i, location in enumerate(lab.locations):
        loc_ctx = f"labs/{slug}.yaml location {i}"
        if location.area not in city.areas:
            report.error(loc_ctx, f"area {location.area!r} is not one of {city.areas}")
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
    return labs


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
