"""Derived-value tests (plan 6.5) and resolution-calculator cases (plan 2.3).

The size-class cases encode the plan 6.5 table, including its typical
examples (Frontier/Noritsu basic = S, "large" = M, HS-1800 full
resolution = L, Imacon/drum = XL). The Notion resolution tables become
additional cases when they are exported in Phase 2.
"""

from datetime import date
from typing import cast

from filmlabs import derive
from filmlabs.schema import Lab, PriceReading, RollScan, Source


def reading(amount: float, day: date) -> PriceReading:
    return PriceReading(
        amount=amount, date=day, source=Source(type="snapshot", ref="notion-labs-2024")
    )


def scan(**overrides: object) -> RollScan:
    base: dict[str, object] = {
        "label": "Standard",
        "formats": ["35mm"],
        "processes": ["c41"],
        "price": [reading(18, date(2026, 12, 1))],
    }
    base.update(overrides)
    return RollScan.model_validate(base)


# --- Size classes (plan 6.5 table) -------------------------------------------


def test_size_class_35mm_boundaries() -> None:
    assert derive.size_class(3.9, "35mm") == "S"
    assert derive.size_class(4, "35mm") == "M"
    assert derive.size_class(11.9, "35mm") == "M"
    assert derive.size_class(12, "35mm") == "L"
    assert derive.size_class(29.9, "35mm") == "L"
    assert derive.size_class(30, "35mm") == "XL"


def test_size_class_120_boundaries() -> None:
    assert derive.size_class(7.9, "120") == "S"
    assert derive.size_class(8, "120") == "M"
    assert derive.size_class(25, "120") == "L"
    assert derive.size_class(60, "120") == "XL"


def test_size_class_unknown_format() -> None:
    assert derive.size_class(48, "4x5") is None


def test_megapixels_from_pixels_is_exact() -> None:
    assert derive.megapixels(pixels=(4000, 4000)) == (16.0, False)


def test_megapixels_from_file_size() -> None:
    assert derive.megapixels(file_size_mb=18, bit_depth=24) == (6.0, False)


def test_megapixels_assumes_bit_depth() -> None:
    assert derive.megapixels(file_size_mb=18, file_type="jpeg") == (6.0, True)
    assert derive.megapixels(file_size_mb=18, file_type="tiff") == (3.0, True)


def test_megapixels_none_without_any_size_info() -> None:
    assert derive.megapixels() is None


def test_resolution_for_scan_option() -> None:
    resolution = derive.resolution_for(scan(file_size_mb=18, bit_depth=24), "35mm")
    assert resolution is not None
    assert resolution.megapixels == 6.0
    assert resolution.size_class == "M"


def test_resolution_uses_variant_pixels_for_frame_size() -> None:
    # The lab publishes exact pixel dimensions per 120 frame size
    # (e.g. Exposure Therapy); they win over the file-size estimate.
    reading16 = [reading(16, date(2026, 12, 1))]
    scan_120 = scan(
        formats=["120"],
        file_size_mb=18,
        bit_depth=24,
        price=None,
        variants=[
            {"frame_sizes": ["645"], "pixels": [2344, 3200], "price": reading16},
            {"frame_sizes": ["6x6"], "pixels": [3152, 3200], "price": reading16},
        ],
    )
    six45 = derive.resolution_for(scan_120, "120", "645")
    assert six45 is not None
    assert six45.pixels == (2344, 3200)
    assert six45.megapixels == 2344 * 3200 / 1_000_000
    assert six45.estimated is False
    six6 = derive.resolution_for(scan_120, "120", "6x6")
    assert six6 is not None and six6.pixels == (3152, 3200)
    # Without a frame size, the file-size estimate is used as before.
    plain = derive.resolution_for(scan_120, "120")
    assert plain is not None and plain.megapixels == 6.0


def test_typical_examples_from_the_class_table() -> None:
    # Frontier/Noritsu basic scan -> S; HS-1800 full resolution -> L;
    # Imacon/drum -> XL.
    assert derive.size_class(3.0, "35mm") == "S"
    assert derive.size_class(20.0, "35mm") == "L"
    assert derive.size_class(48.0, "35mm") == "XL"


# --- Prices ------------------------------------------------------------------


def test_price_change() -> None:
    readings = [reading(10, date(2026, 12, 1)), reading(8, date(2024, 10, 28))]
    assert derive.current_price(readings).amount == 10
    assert derive.price_change(readings) == 2
    assert derive.price_change([reading(10, date(2026, 12, 1))]) is None


def test_last_verified_takes_newest_anywhere() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {
                    "format": "35mm",
                    "process": "c41",
                    "price": [reading(8, date(2026, 12, 1))],
                    "turnaround": "1d",
                }
            ],
            "roll_scans": [
                {
                    "label": "S",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "price": [reading(18, date(2024, 10, 28))],
                }
            ],
        }
    )
    assert derive.last_verified(lab) == date(2026, 12, 1)


def test_job_total() -> None:
    assert derive.job_total(8, 10, False) == (18, False)
    assert derive.job_total(8, 10, True) == (10, False)
    assert derive.job_total(8, 10, "unknown") == (18, True)
    assert derive.job_total(None, 10, "unknown") == (None, True)
    assert derive.job_total(None, 10, False) == (None, True)


def test_scan_price_for_variants() -> None:
    option = scan(
        price=None,
        variants=[
            {
                "frame_sizes": ["645", "6x6"],
                "pixels": [4000, 4000],
                "price": [reading(30, date(2026, 12, 1))],
            },
            {
                "frame_sizes": ["6x7", "6x9"],
                "pixels": [5000, 4000],
                "price": [reading(34, date(2026, 12, 1))],
            },
        ],
    )
    assert derive.scan_price_for(option, "6x7") == 34
    assert derive.scan_price_for(option, "6x6") == 30
    assert derive.scan_price_for(option) == 30  # "any": cheapest variant
    assert derive.scan_price_range(option) == (30, 34)


def test_cheapest_and_best_roll_scan() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Low",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "price": [reading(14, date(2026, 12, 1))],
                },
                {
                    "label": "High",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "price": [reading(30, date(2026, 12, 1))],
                },
                {
                    "label": "Per frame",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "billing": "per_frame",
                    "price": [reading(1, date(2026, 12, 1))],
                },
            ],
        }
    )
    cheapest = derive.cheapest_roll_scan(lab, "35mm", "c41")
    best = derive.best_roll_scan(lab, "35mm", "c41")
    assert cheapest is not None and cheapest[1] == 14
    assert best is not None and best[1] == 30
    assert all(s.billing == "per_roll" for s in derive.roll_scans_for(lab, "35mm", "c41"))


def test_price_per_mb() -> None:
    assert derive.price_per_mb(18, 18) == 1.0
    assert derive.price_per_mb(18, None) is None


# --- Resolution calculator (plan 2.3) ----------------------------------------


def test_print_sizes_at_300_and_200_dpi() -> None:
    assert derive.print_at_dpi((3000, 2000), 300) == (10.0, 2000 / 300)
    # 1200x1800 at 300 dpi is a 4x6 print; at 200 dpi it is 6x9 inches,
    # which still only fits a 5x7 standard size.
    assert derive.largest_standard_print((1200, 1800), 300) == (4, 6)
    assert derive.largest_standard_print((1200, 1800), 200) == (5, 7)


def test_calculator_report_full_form() -> None:
    report = derive.calculator_report(
        pixels=(4000, 4000),
        file_size_mb=None,
        bit_depth=None,
        file_type=None,
        film_format="120",
    )
    assert report["megapixels"] == 16.0
    assert report["estimated"] is False
    assert report["size_class"] == "M"
    print_300 = cast(dict[str, object], report["print_300dpi"])
    assert print_300["standard"] == (8, 10)


def test_calculator_report_estimated_from_file_size() -> None:
    report = derive.calculator_report(
        pixels=None,
        file_size_mb=18,
        bit_depth=24,
        file_type="jpeg",
        film_format="35mm",
    )
    assert report["megapixels"] == 6.0
    assert report["estimated"] is False  # bit depth was given
    assert report["size_class"] == "M"


def test_calculator_report_without_size_info() -> None:
    report = derive.calculator_report(
        pixels=None, file_size_mb=None, bit_depth=None, file_type=None, film_format="35mm"
    )
    assert report["megapixels"] is None
    assert report["size_class"] is None
