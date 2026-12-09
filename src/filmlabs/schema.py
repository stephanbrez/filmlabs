"""Pydantic models for lab, city and equipment data (plan section 6).

Single source of truth for the data format. Loading is strict: no silent
type conversion (plan section 7). Shorthand prices (a bare ``price: 18``)
are expanded by :func:`expand_lab` before validation, using the lab's
``prices_as_of``.
"""

from __future__ import annotations

import copy
import datetime as dt
import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Process = Literal["c41", "bw", "e6"]
RollFormat = Literal["35mm", "120"]
SheetFormat = Literal["4x5", "5x7", "8x10"]
FilmFormat = RollFormat | SheetFormat
FrameSize = Literal["645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17", "all", "unknown"]
PriceKind = Literal["exact", "from"]
SourceType = Literal[
    "website",
    "price_list",
    "receipt",
    "in_person",
    "phone",
    "lab_staff",
    "snapshot",
    "sample_file",
]
DeliveryMethod = Literal["download", "email", "usb", "cd", "ftp"]
EquipmentCategory = Literal[
    "minilab",
    "virtual-drum",
    "drum",
    "flatbed",
    "camera",
    "dip-dunk",
    "roller-transport",
    "rotary",
]
SpecialtyType = Literal["drum", "virtual-drum", "flatbed", "camera", "rental", "other"]
Turnaround = Annotated[str, Field(pattern=r"^(same-day|[1-9][0-9]*d)$")]

# Sources that come from a Tally submission (plan 6.3). sample_file is a
# contributor's delivered scan; only its dimensions, file type and depth
# reach the repo (plan 6.3).
_SUBMISSION_SOURCE_TYPES = {
    "price_list",
    "receipt",
    "in_person",
    "phone",
    "lab_staff",
    "sample_file",
}

# Turnaround options shown in the job picker (plan 2.1), in display order.
TURNAROUND_ORDER = ["same-day"] + [f"{n}d" for n in range(1, 8)]


class ShorthandError(ValueError):
    """A shorthand price was used where it cannot be expanded."""


def _coerce_money(value: object) -> object:
    # YAML writes prices as ints when they have no decimals. Accepting
    # int for a money field is a deliberate, documented widening, not a
    # silent type conversion; everything else stays strict.
    if isinstance(value, bool) or not isinstance(value, int):
        return value
    return float(value)


Money = Annotated[float, BeforeValidator(_coerce_money)]


def _coerce_pixels(value: object) -> object:
    # Structural conversion only: a YAML sequence into a 2-tuple.
    if isinstance(value, list):
        return tuple(value)
    return value


Pixels = Annotated[tuple[int, int], BeforeValidator(_coerce_pixels)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Source(StrictModel):
    type: SourceType
    url: str | None = None
    submission: str | None = None
    ref: str | None = None

    @model_validator(mode="after")
    def _required_fields(self) -> Source:
        if self.type == "website" and not self.url:
            raise ValueError("website source requires url")
        if self.type in _SUBMISSION_SOURCE_TYPES and not self.submission:
            raise ValueError(f"{self.type} source requires a Tally submission id")
        if self.type == "snapshot" and not self.ref:
            raise ValueError("snapshot source requires ref")
        if self.url is not None and self.type != "website":
            raise ValueError("url is only allowed on website sources")
        if self.submission is not None and self.type == "website":
            raise ValueError("submission is only allowed on non-website sources")
        return self


class PriceReading(StrictModel):
    amount: Money
    kind: PriceKind = "exact"
    date: dt.date
    source: Source

    @field_validator("amount")
    @classmethod
    def _positive(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("price must be greater than 0")
        return value

    @field_validator("date")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        if value > dt.date.today():
            raise ValueError(f"price date {value} is in the future")
        return value


class PricesAsOf(StrictModel):
    date: dt.date
    source: Source


def slugify(name: str) -> str:
    """The slug a lab file must be named after (plan 7.1)."""
    parts = re.findall(r"[a-z0-9]+", name.lower())
    return "-".join(parts) if parts else "unnamed-lab"


class Contact(StrictModel):
    email: str | None = None
    instagram: str | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError(f"not a valid email address: {value!r}")
        return value

    @field_validator("instagram")
    @classmethod
    def _handle(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9._]{1,30}", value):
            raise ValueError(f"instagram must be a handle without @ or URL: {value!r}")
        return value


class Location(StrictModel):
    address: str
    area: str
    lat: float | None = None
    lng: float | None = None
    phone: str | None = None
    hours: str | None = None
    hours_verified: dt.date | None = None

    @model_validator(mode="after")
    def _paired_fields(self) -> Location:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        if (self.hours is None) != (self.hours_verified is None):
            raise ValueError("hours requires hours_verified")
        return self


class Developing(StrictModel):
    format: RollFormat
    process: Process
    price: list[PriceReading]
    turnaround: Turnaround | None = None  # unknown until the lab publishes one


class AddOn(StrictModel):
    label: str
    price: list[PriceReading]


class ResolutionSpec(StrictModel):
    # The size exactly as the lab publishes it, in the lab's own units
    # (plan 6.2). One or more measures; `not_published` says what the lab
    # does give when there is no measurable size. Never convert by hand:
    # derive applies the 6.5.2 rules.
    pixels: Pixels | None = None
    megapixels: Money | None = None
    short_side_px: int | None = None
    long_side_px: int | None = None
    dpi: Money | None = None
    file_size_mb: Money | None = None
    not_published: str | None = None
    source: Source | None = None  # 6.3: e.g. a contributor's sample file

    @field_validator("dpi", "file_size_mb", "megapixels")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("resolution measures must be greater than 0")
        return value

    @model_validator(mode="after")
    def _has_measure_or_note(self) -> ResolutionSpec:
        measures = (
            self.pixels,
            self.megapixels,
            self.short_side_px,
            self.long_side_px,
            self.dpi,
            self.file_size_mb,
        )
        if all(m is None for m in measures) and self.not_published is None:
            raise ValueError("resolution needs a measure or not_published")
        return self


class ScanVariant(StrictModel):
    # A variant may narrow any of the option's dimensions (plan 6.2); a
    # key left out means "all of the option's values", frame_sizes
    # defaults to all. It may also override file_size_mb, pixels and
    # resolution (6.2).
    formats: list[RollFormat] | None = None
    processes: list[Process] | None = None
    frame_sizes: list[FrameSize] = Field(default=["all"])
    pixels: Pixels | None = None  # legacy until the Phase 2c migration: use resolution
    file_size_mb: Money | None = None  # legacy until the Phase 2c migration: use resolution
    resolution: ResolutionSpec | None = None
    price: list[PriceReading]

    @field_validator("file_size_mb")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("file_size_mb must be greater than 0")
        return value


class RollScan(StrictModel):
    label: str
    formats: list[RollFormat] = Field(min_length=1)
    processes: list[Process] = Field(min_length=1)
    includes_dev: bool | Literal["unknown"] = "unknown"
    billing: Literal["per_roll", "per_frame"] = "per_roll"
    file_type: Literal["jpeg", "tiff", "raw"] | None = None
    file_size_mb: Money | None = None  # legacy until the Phase 2c migration: use resolution
    bit_depth: Literal[8, 16, 24, 32, 48] | None = None  # per channel after the 2c migration
    resolution: ResolutionSpec | None = None
    scanner: str | None = None
    price: list[PriceReading] | None = None
    variants: list[ScanVariant] | None = None
    add_ons: list[AddOn] | None = None

    @field_validator("file_size_mb")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("file_size_mb must be greater than 0")
        return value

    @model_validator(mode="after")
    def _price_or_variants(self) -> RollScan:
        if (self.price is None) == (self.variants is None):
            raise ValueError("exactly one of price or variants is required")
        return self

    @model_validator(mode="after")
    def _depth_fields(self) -> RollScan:
        # 7.1: 16 bits per channel on a JPEG does not exist. Labs saying
        # "24-bit"/"48-bit" mean 8/16 per channel (6.2); the old total-bit
        # values stay readable until the Phase 2c data migration converts
        # them (step 3), which also drops the redundant bit_depth on JPEG
        # options (D1 makes it 8-bit anyway) and tightens this to 8 | 16.
        return self


class SpecialtyVariant(StrictModel):
    formats: list[FilmFormat] = Field(min_length=1)
    price: list[PriceReading] | None = None
    output: str | None = None
    quote_required: bool = False

    @model_validator(mode="after")
    def _price_or_quote(self) -> SpecialtyVariant:
        if self.price is None and not self.quote_required:
            raise ValueError("a specialty variant needs a price or quote_required")
        if self.price is not None and self.quote_required:
            raise ValueError("a specialty variant cannot have both price and quote_required")
        return self


class SpecialtyScan(StrictModel):
    type: SpecialtyType
    label: str
    billing: Literal["per_frame", "per_hour", "quote"]
    scanner: str | None = None
    variants: list[SpecialtyVariant] = Field(min_length=1)
    notes: str | None = None


class SheetFilm(StrictModel):
    develops: list[Process] | None = None  # omitted = unknown; [] = no
    sizes: list[SheetFormat] = Field(default_factory=list)
    price_per_sheet: list[PriceReading] | None = None
    notes: str | None = None


class Lab(StrictModel):
    name: str
    status: Literal["open", "closed", "unverified"] = "unverified"
    website: str | None = None
    contact: Contact | None = None
    locations: list[Location] = Field(min_length=1)
    delivery: list[DeliveryMethod] = []
    minimum_charge: Money | None = None
    notes: str | None = None
    prices_as_of: PricesAsOf | None = None
    developing: list[Developing] = []
    roll_scans: list[RollScan] = []
    specialty_scans: list[SpecialtyScan] = []
    sheet_film: SheetFilm | None = None
    processing_equipment: list[str] = []

    @field_validator("minimum_charge")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("minimum_charge must be greater than 0")
        return value


class MapSettings(StrictModel):
    center: Annotated[tuple[float, float], BeforeValidator(_coerce_pixels)]
    zoom: float


class FormSettings(StrictModel):
    tally_id: str


Coord = Annotated[tuple[float, float], BeforeValidator(_coerce_pixels)]
Bounds = Annotated[tuple[Coord, Coord], BeforeValidator(_coerce_pixels)]


class City(StrictModel):
    name: str
    short_name: str
    site_url: str
    map: MapSettings
    bounds: Bounds
    area_label: str
    areas: list[str] = Field(min_length=1)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    locale: str
    units: Literal["in", "cm"]
    timezone: str
    phone_region: str = Field(pattern=r"^[A-Z]{2}$")
    form: FormSettings | None = None

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        from zoneinfo import ZoneInfo

        ZoneInfo(value)  # raises ZoneInfoNotFoundError for unknown names
        return value


class EquipmentEntry(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    name: str
    kind: Literal["scanner", "processor"]
    category: EquipmentCategory
    description: str


# --- Shorthand expansion (plan 6.2) -----------------------------------------

_PRICE_PATHS = (
    ("developing", "*", "price"),
    ("roll_scans", "*", "price"),
    ("roll_scans", "*", "variants", "*", "price"),
    ("roll_scans", "*", "add_ons", "*", "price"),
    ("specialty_scans", "*", "variants", "*", "price"),
    ("sheet_film", "price_per_sheet"),
)


def _reading(amount: float, as_of: dict[str, object]) -> dict[str, object]:
    return {"amount": amount, "date": as_of["date"], "source": copy.deepcopy(as_of["source"])}


def _expand(value: object, as_of: dict[str, object] | None, where: str) -> object:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    if as_of is None:
        raise ShorthandError(f"{where}: shorthand price without prices_as_of")
    if "date" not in as_of or "source" not in as_of:
        raise ShorthandError(f"{where}: prices_as_of needs a date and a source")
    return [_reading(float(value), as_of)]


def _expand_at(
    node: object, path: tuple[str, ...], as_of: dict[str, object] | None, where: str
) -> None:
    """Expand prices in place along ``path``; ``*`` = each list element."""
    if not path:
        return
    key, rest = path[0], path[1:]
    if key == "*":
        if isinstance(node, list):
            for i, item in enumerate(node):
                _expand_at(item, rest, as_of, f"{where}[{i}]")
        return
    if not isinstance(node, dict) or key not in node:
        return
    child = node[key]
    if not rest:
        node[key] = _expand(child, as_of, f"{where}.{key}")
    else:
        _expand_at(child, rest, as_of, f"{where}.{key}")


def expand_lab(raw: dict[str, object]) -> dict[str, object]:
    """Expand shorthand prices (bare numbers) into dated price readings.

    Returns a new dict; raises :class:`ShorthandError` when a shorthand
    price appears without ``prices_as_of``. Structural conversion only;
    value checks stay with Pydantic.
    """
    data = copy.deepcopy(raw)
    as_of = data.get("prices_as_of")
    if as_of is not None and not isinstance(as_of, dict):
        raise ShorthandError("prices_as_of must be a mapping with date and source")

    for path in _PRICE_PATHS:
        _expand_at(data, path, as_of, "lab")
    return data
