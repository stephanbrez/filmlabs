"""Schema, strictness and shorthand-expansion tests (plan 6.2, 7)."""

from datetime import date
from typing import cast

import pytest
from pydantic import ValidationError

from filmlabs.schema import Lab, ShorthandError, expand_lab, slugify


def lab_dict(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "Test Lab",
        "locations": [{"address": "1 Test St", "area": "north"}],
    }
    base.update(overrides)
    return base


def test_slugify() -> None:
    assert slugify("Griffin Editions") == "griffin-editions"
    assert slugify("B&H") == "b-h"
    assert slugify("5R Photo Lab") == "5r-photo-lab"
    assert slugify("Picture House + thesmalldarkroom") == "picture-house-thesmalldarkroom"


def test_expand_shorthand_uses_prices_as_of() -> None:
    raw = lab_dict(
        prices_as_of={
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://lab.example.com"},
        },
        developing=[{"format": "35mm", "process": "c41", "price": 8, "turnaround": "1d"}],
    )
    lab = Lab.model_validate(expand_lab(raw))
    reading = lab.developing[0].price[0]
    assert reading.amount == 8.0
    assert reading.date == date(2026, 12, 1)
    assert reading.source.type == "website"
    assert reading.source.url == "https://lab.example.com"


def test_expand_shorthand_without_prices_as_of_raises() -> None:
    raw = lab_dict(
        developing=[{"format": "35mm", "process": "c41", "price": 8, "turnaround": "1d"}],
    )
    with pytest.raises(ShorthandError):
        expand_lab(raw)


def test_expand_leaves_full_form_alone() -> None:
    price = [
        {
            "amount": 8.0,
            "date": date(2026, 1, 1),
            "source": {"type": "snapshot", "ref": "notion-labs-2024"},
        }
    ]
    raw = lab_dict(
        developing=[{"format": "35mm", "process": "c41", "price": price, "turnaround": "1d"}]
    )
    expanded = expand_lab(raw)
    devs = cast(list[dict[str, object]], expanded["developing"])
    assert devs[0]["price"] == price


def test_expand_reaches_variants_add_ons_and_sheet_film() -> None:
    raw = lab_dict(
        prices_as_of={
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://lab.example.com"},
        },
        roll_scans=[
            {
                "label": "Large",
                "formats": ["120"],
                "processes": ["c41"],
                "variants": [{"frame_sizes": ["6x6"], "price": 30}],
                "add_ons": [{"label": "TIFF", "price": 5}],
            }
        ],
        specialty_scans=[
            {
                "type": "drum",
                "label": "Drum",
                "billing": "per_frame",
                "variants": [{"formats": ["35mm"], "price": 50}],
            }
        ],
        sheet_film={"sizes": ["4x5"], "price_per_sheet": 6},
    )
    lab = Lab.model_validate(expand_lab(raw))
    variants = lab.roll_scans[0].variants
    add_ons = lab.roll_scans[0].add_ons
    assert variants is not None and add_ons is not None
    assert variants[0].price[0].amount == 30.0
    assert add_ons[0].price[0].amount == 5.0
    specialty_price = lab.specialty_scans[0].variants[0].price
    assert specialty_price is not None
    assert specialty_price[0].amount == 50.0
    assert lab.sheet_film is not None
    assert lab.sheet_film.price_per_sheet is not None
    assert lab.sheet_film.price_per_sheet[0].amount == 6.0


def test_expand_does_not_mutate_input() -> None:
    raw = lab_dict(
        prices_as_of={
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://lab.example.com"},
        },
        developing=[{"format": "35mm", "process": "c41", "price": 8, "turnaround": "1d"}],
    )
    expand_lab(raw)
    devs = cast(list[dict[str, object]], raw["developing"])
    assert devs[0]["price"] == 8


def test_strict_rejects_int_format() -> None:
    # Formats are always strings; 120 unquoted must fail (plan 6.2).
    raw = lab_dict(developing=[{"format": 120, "process": "c41", "price": 8, "turnaround": "1d"}])
    with pytest.raises(ValidationError):
        Lab.model_validate(raw)


def test_strict_rejects_unknown_fields() -> None:
    raw = lab_dict(nickname="nope")
    with pytest.raises(ValidationError):
        Lab.model_validate(raw)


def test_strict_rejects_non_positive_price() -> None:
    raw = lab_dict(
        developing=[
            {
                "format": "35mm",
                "process": "c41",
                "price": [
                    {
                        "amount": 0,
                        "date": date(2026, 1, 1),
                        "source": {"type": "snapshot", "ref": "x"},
                    }
                ],
                "turnaround": "1d",
            }
        ],
    )
    with pytest.raises(ValidationError):
        Lab.model_validate(raw)


def test_strict_rejects_future_date() -> None:
    raw = lab_dict(
        developing=[
            {
                "format": "35mm",
                "process": "c41",
                "price": [
                    {
                        "amount": 8,
                        "date": date(2100, 1, 1),
                        "source": {"type": "snapshot", "ref": "x"},
                    }
                ],
                "turnaround": "1d",
            }
        ],
    )
    with pytest.raises(ValidationError):
        Lab.model_validate(raw)


def test_source_field_rules() -> None:
    with pytest.raises(ValidationError):
        Lab.model_validate(
            lab_dict(
                developing=[
                    {
                        "format": "35mm",
                        "process": "c41",
                        "price": [
                            {"amount": 8, "date": date(2026, 1, 1), "source": {"type": "website"}}
                        ],
                        "turnaround": "1d",
                    }
                ]
            )
        )
    with pytest.raises(ValidationError):
        Lab.model_validate(
            lab_dict(
                developing=[
                    {
                        "format": "35mm",
                        "process": "c41",
                        "price": [
                            {
                                "amount": 8,
                                "date": date(2026, 1, 1),
                                "source": {"type": "price_list"},
                            }
                        ],
                        "turnaround": "1d",
                    }
                ]
            )
        )
    with pytest.raises(ValidationError):
        Lab.model_validate(
            lab_dict(
                developing=[
                    {
                        "format": "35mm",
                        "process": "c41",
                        "price": [
                            {"amount": 8, "date": date(2026, 1, 1), "source": {"type": "snapshot"}}
                        ],
                        "turnaround": "1d",
                    }
                ]
            )
        )


def test_roll_scan_needs_price_or_variants() -> None:
    raw = lab_dict(roll_scans=[{"label": "X", "formats": ["35mm"], "processes": ["c41"]}])
    with pytest.raises(ValidationError):
        Lab.model_validate(raw)


def test_location_paired_fields() -> None:
    with pytest.raises(ValidationError):
        Lab.model_validate(
            lab_dict(locations=[{"address": "1 Test St", "area": "north", "lat": 41.0}])
        )
    with pytest.raises(ValidationError):
        Lab.model_validate(
            lab_dict(
                locations=[{"address": "1 Test St", "area": "north", "hours": "Mo-Fr 10:00-19:00"}]
            )
        )


def test_minimum_charge_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Lab.model_validate(lab_dict(minimum_charge=0))


def test_variant_may_narrow_formats_processes_and_sizes() -> None:
    raw = lab_dict(
        prices_as_of={
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://lab.example.com"},
        },
        roll_scans=[
            {
                "label": "Process + scan",
                "formats": ["35mm", "120"],
                "processes": ["c41", "bw"],
                "includes_dev": True,
                "resolution": {"file_size_mb": 18},
                "price": None,
                "variants": [
                    {"formats": ["35mm"], "processes": ["bw"], "price": 19},
                    {"formats": ["120"], "resolution": {"file_size_mb": 12}, "price": 16},
                ],
            }
        ],
    )
    lab = Lab.model_validate(expand_lab(raw))
    variants = lab.roll_scans[0].variants
    assert variants is not None
    assert variants[0].formats == ["35mm"]
    assert variants[0].processes == ["bw"]
    assert variants[0].frame_sizes == ["all"]  # frame_sizes defaults to all
    assert variants[1].resolution is not None
    assert variants[1].resolution.file_size_mb == 12.0
