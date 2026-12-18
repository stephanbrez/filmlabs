"""Validator tests against fixture labs, valid and invalid (plan 7)."""

import copy
import shutil
from datetime import date
from pathlib import Path
from typing import cast

import yaml

from filmlabs.validate import validate_all

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def city_copy(tmp_path: Path) -> Path:
    data_dir = tmp_path / "city"
    shutil.copytree(FIXTURES, data_dir)
    return data_dir


def first(lab: dict[str, object], key: str) -> dict[str, object]:
    """First item of a lab section that is a list of mappings."""
    return cast(list[dict[str, object]], lab[key])[0]


def lab_path(data_dir: Path) -> Path:
    return data_dir / "labs" / "valid-lab.yaml"


def load_lab(data_dir: Path) -> dict[str, object]:
    return cast(dict[str, object], yaml.safe_load(lab_path(data_dir).read_text(encoding="utf-8")))


def save_lab(data_dir: Path, lab: dict[str, object]) -> None:
    lab_path(data_dir).write_text(yaml.safe_dump(lab, sort_keys=False), encoding="utf-8")


def test_valid_fixture_has_no_errors_and_no_warnings() -> None:
    report = validate_all(FIXTURES)
    assert report.ok, report.errors
    assert not report.warnings, report.warnings


def test_missing_data_dir_errors_on_city(tmp_path: Path) -> None:
    report = validate_all(tmp_path)
    assert not report.ok
    assert any("missing city.yaml" in e for e in report.errors)


def test_empty_labs_dir_warns(tmp_path: Path) -> None:
    (tmp_path / "labs").mkdir()
    (tmp_path / "city.yaml").write_text(
        (FIXTURES / "city.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    report = validate_all(tmp_path)
    assert report.ok
    assert report.warnings


def test_file_name_must_match_slug(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    lab["name"] = "Renamed Lab"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("does not match" in e for e in report.errors)


def test_address_without_postal_code_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["address"] = "1 Test St"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("postal code" in e for e in report.errors)


def test_duplicate_names_error(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    lab["name"] = "Other Valid Lab"
    (data_dir / "labs" / "other-valid-lab.yaml").write_text(
        yaml.safe_dump(lab, sort_keys=False), encoding="utf-8"
    )
    # Second copy under a matching slug is fine; now make a third that
    # duplicates the first name.
    lab["name"] = "Valid Lab"
    (data_dir / "labs" / "valid-lab-two.yaml").write_text(
        yaml.safe_dump(lab, sort_keys=False), encoding="utf-8"
    )
    report = validate_all(data_dir)
    assert any("duplicate lab name" in e for e in report.errors)


def test_area_must_be_in_city(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["area"] = "west"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("not one of" in e for e in report.errors)


def test_coordinates_outside_bounds_error(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["lat"] = 42.5
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("outside city bounds" in e for e in report.errors)


def test_missing_coordinates_warn(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    del first(lab, "locations")["lat"], first(lab, "locations")["lng"]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("geocoding pending" in w for w in report.warnings)


def test_invalid_phone_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["phone"] = "555-1234"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("phone" in e for e in report.errors)


def test_invalid_hours_error(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["hours"] = "Mo-Fr whenever"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("opening_hours" in e for e in report.errors)


def test_old_hours_verified_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "locations")["hours_verified"] = date(2024, 1, 1)
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("hours_verified" in w for w in report.warnings)


def test_unknown_scanner_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "roll_scans")["scanner"] = "nonexistent-scanner"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("unknown scanner id" in e for e in report.errors)


def test_readings_must_be_newest_first(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "developing")["price"] = [
        {
            "amount": 8,
            "date": date(2024, 10, 28),
            "source": {"type": "snapshot", "ref": "notion-labs-2024"},
        },
        {
            "amount": 9,
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        },
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("not newest-first" in e for e in report.errors)


def test_duplicate_reading_dates_error(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "developing")["price"] = [
        {
            "amount": 8,
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        },
        {
            "amount": 9,
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        },
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("share the date" in e for e in report.errors)


def test_shorthand_without_prices_as_of_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    del lab["prices_as_of"]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("without prices_as_of" in e for e in report.errors)


def test_frame_size_in_two_variants_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    large = cast(list[dict[str, object]], lab["roll_scans"])[1]
    cast(list[dict[str, object]], large["variants"])[1]["frame_sizes"] = ["645"]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert any("645 is matched by variants [0, 1]" in e for e in report.errors)


def test_includes_dev_unknown_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "roll_scans")["includes_dev"] = "unknown"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("includes_dev" in w for w in report.warnings)


def test_scan_without_size_info_errors(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    del first(lab, "roll_scans")["resolution"]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok
    assert any("no resolution" in e for e in report.errors)


def test_from_price_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "developing")["price"] = [
        {
            "amount": 8,
            "kind": "from",
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        }
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("kind: from" in w for w in report.warnings)


def test_big_price_change_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "developing")["price"] = [
        {
            "amount": 14,
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        },
        {
            "amount": 8,
            "date": date(2024, 10, 28),
            "source": {"type": "snapshot", "ref": "notion-labs-2024"},
        },
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("changed by" in w for w in report.warnings)


def test_yelp_website_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    lab["website"] = "https://www.yelp.com/biz/some-lab"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("Yelp or Instagram" in w for w in report.warnings)


def test_old_website_sourced_price_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "developing")["price"] = [
        {
            "amount": 8,
            "date": date(2025, 1, 1),
            "source": {"type": "website", "url": "https://validlab.example.com"},
        }
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("older than 12 months" in w for w in report.warnings)


def test_higher_class_cheaper_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    # Standard is 6 MP (class M) at $18; add a 48 MP option (XL) at $10.
    first(lab, "roll_scans")["price"] = 18
    scans = cast(list[dict[str, object]], lab["roll_scans"])
    scans.append(
        {
            "label": "Huge",
            "formats": ["35mm"],
            "processes": ["c41"],
            "includes_dev": True,
            "file_type": "jpeg",
            "resolution": {"pixels": [8000, 6000]},
            "price": 10,
        }
    )
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("costs less" in w for w in report.warnings)


# --- Menu modelling (plan 6.6, 7.1, 7.2; Phase 2b step 2) ---------------------
#
# These land as warnings in step 2 and become errors in step 3 once
# every lab file is merged (plan decision 2026-12-08).


def _append_scan(lab: dict[str, object], scan: dict[str, object]) -> None:
    cast(list[dict[str, object]], lab["roll_scans"]).append(scan)


def test_duplicate_labels_error(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    standard = first(lab, "roll_scans")
    _append_scan(lab, copy.deepcopy(standard))
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok  # an error since the Phase 2b step 3 data merge
    assert any("two roll-scan options with the label 'Standard'" in e for e in report.errors)


def test_variant_values_must_be_among_the_options(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    large = cast(dict[str, object], cast(list[object], lab["roll_scans"])[1])
    variants = cast(list[dict[str, object]], large["variants"])
    variants[0]["formats"] = ["35mm"]  # the option only covers "120"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok
    assert any("formats ['35mm'] are not among" in e for e in report.errors)


def test_variant_covering_a_combination_twice(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    large = cast(dict[str, object], cast(list[object], lab["roll_scans"])[1])
    large["variants"] = [
        {"frame_sizes": ["all"], "price": 30},
        {"frame_sizes": ["645"], "price": 28},
    ]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok
    assert any("matched by variants [0, 1]" in e for e in report.errors)


def test_format_matched_by_no_variant(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    large = cast(dict[str, object], cast(list[object], lab["roll_scans"])[1])
    large["formats"] = ["120", "35mm"]
    large["variants"] = [{"formats": ["35mm"], "frame_sizes": ["all"], "price": 30}]
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok
    assert any("120 c41 is matched by no variant" in e for e in report.errors)


def test_split_options_warn(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    # Standard is a bundle at 6 MP; a second bundle with the same size
    # and coverage under a different label looks like one product split.
    _append_scan(
        lab,
        {
            "label": "Standard (B&W)",
            "formats": ["35mm"],
            "processes": ["c41"],
            "includes_dev": True,
            "file_type": "jpeg",
            "resolution": {"pixels": [3000, 2000]},
            "price": 18,
        },
    )
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("probably one product split in two" in w for w in report.warnings)


def test_renamed_option_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    # Standard's history holds the old 18 price; a second option priced 18
    # is that option under its old name (the B&H ingest kept both).
    standard = first(lab, "roll_scans")
    standard["price"] = [
        {
            "amount": 20,
            "date": date(2026, 12, 1),
            "source": {"type": "website", "url": "https://validlab.example.com/prices"},
        },
        {
            "amount": 18,
            "date": date(2024, 6, 1),
            "source": {"type": "website", "url": "https://validlab.example.com/prices"},
        },
    ]
    _append_scan(
        lab,
        {
            "label": "Standard (old)",
            "formats": ["35mm"],
            "processes": ["c41"],
            "includes_dev": True,
            "file_type": "jpeg",
            "resolution": {"not_published": "tier name only"},
            "price": 18,
        },
    )
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("earlier price list of 'Standard'" in w for w in report.warnings)


def test_renamed_option_ignores_different_prices(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    # Same coverage but a price nowhere in Standard's history: not evidence
    # of a rename.
    _append_scan(
        lab,
        {
            "label": "Standard (other)",
            "formats": ["35mm"],
            "processes": ["c41"],
            "includes_dev": True,
            "file_type": "jpeg",
            "resolution": {"not_published": "tier name only"},
            "price": 25,
        },
    )
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not any("earlier price list" in w for w in report.warnings)


def test_bundle_without_developing_entry_warns(tmp_path: Path) -> None:
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    # The lab develops only 35mm C-41 and E-6 but sells a 120 E-6 bundle.
    _append_scan(
        lab,
        {
            "label": "Develop & Scan E-6",
            "formats": ["120"],
            "processes": ["e6"],
            "includes_dev": True,
            "file_type": "jpeg",
            "resolution": {"file_size_mb": 18},
            "price": 20,
        },
    )
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert report.ok
    assert any("bundle 'Develop & Scan E-6' covers [('120', 'e6')]" in w for w in report.warnings)


def test_scanner_category_must_match_scan_type(tmp_path: Path) -> None:
    # A named scanner must be a machine of the scan's type category;
    # otherwise the equipment page would list the lab under the wrong
    # machine (plan 7).
    data_dir = city_copy(tmp_path)
    lab = load_lab(data_dir)
    first(lab, "specialty_scans")["scanner"] = "example-minilab-scanner"
    save_lab(data_dir, lab)
    report = validate_all(data_dir)
    assert not report.ok
    assert any("is a minilab machine" in e for e in report.errors)


def test_ambiguous_category_warns_when_unnamed(tmp_path: Path) -> None:
    # Deriving the machine from a scan's type only works while the category
    # has one machine; the day it gains a second, the validator flags the
    # unnamed scans so machines get named (plan 7).
    data_dir = city_copy(tmp_path)
    equip = data_dir / "equipment.yaml"
    equip.write_text(
        equip.read_text(encoding="utf-8")
        + "\n- id: example-drum-2\n  name: Example Drum 2\n  kind: scanner\n"
        "  category: drum\n  description: Second drum machine.\n",
        encoding="utf-8",
    )
    report = validate_all(data_dir)
    assert report.ok, report.errors
    assert any("drum now has 2 machines" in w for w in report.warnings)
