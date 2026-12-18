"""Derived-value tests (plan 6.5) and resolution-calculator cases (plan 2.3).

The scan-level cases encode plan 6.5.3 (online level, largest print at
300 DPI, effective DPI and detail level) plus the Phase 2e test cases
(plan 9, Phase 2e step 1): Full Spectrum's 6x9 24 MP scan, the same
megapixels from 35mm, Nice Film Club's 120 estimates, West Lab, the 6x7
full-detail minimum and a scan just below the online width.
"""

from datetime import date
from pathlib import Path
from typing import cast

import pytest

from filmlabs import derive
from filmlabs.schema import Lab, PriceReading, ResolutionSpec, RollScan, Source
from filmlabs.validate import Report, _load_city, _load_equipment, _load_labs

ROOT = Path(__file__).resolve().parents[2]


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


# --- Scan levels: online, print, detail (plan 6.5.3) --------------------------


def test_online_level_needs_1080_px_short_side() -> None:
    # A scan just below 1080 px: below the online level, and it does not
    # fill a 4x6 at 300 DPI either (Phase 2e test case).
    at = derive.derive_resolution(ResolutionSpec(pixels=(1620, 1080)), "35mm", ["35mm"], None, None)
    assert at.online is True
    below = derive.derive_resolution(
        ResolutionSpec(pixels=(1600, 1079)), "35mm", ["35mm"], None, None
    )
    assert below.online is False
    assert below.print_size is None
    assert below.detail == derive.DETAIL_PARTIAL
    assert (
        derive.derive_resolution(
            ResolutionSpec(not_published="tier name only"), "35mm", ["35mm"], None, None
        ).online
        is None
    )


def test_largest_print_at_300_dpi() -> None:
    # 4000x6000 px fills 11x14 at 300 DPI but not 16x20 (4800 px short).
    res = derive.derive_resolution(
        ResolutionSpec(pixels=(4000, 6000)), "35mm", ["35mm"], None, None
    )
    assert res.print_size == (11, 14)
    # A scan at the online level that fills no standard print: none.
    res = derive.derive_resolution(
        ResolutionSpec(pixels=(1440, 1080)), "35mm", ["35mm"], None, None
    )
    assert res.print_size is None and res.online is True


def test_detail_levels() -> None:
    # Effective DPI >= the 4,000 DPI reference is "Full detail".
    full = derive.derive_resolution(ResolutionSpec(dpi=4000), "35mm", ["35mm"], None, None)
    assert full.effective_dpi == pytest.approx(4000)
    assert full.detail == derive.DETAIL_FULL
    # Below it, 35mm is "Partial detail"; 120 compares against a full
    # 35mm scan (P35 = 21.4 MP at 4,000 DPI).
    partial = derive.derive_resolution(ResolutionSpec(dpi=2000), "35mm", ["35mm"], None, None)
    assert partial.detail == derive.DETAIL_PARTIAL
    beyond = derive.derive_resolution(ResolutionSpec(dpi=2000), "120", ["120"], None, None, "6x9")
    assert beyond.mp == pytest.approx(2000 * (84 / 25.4) * 2000 * (56 / 25.4) / 1e6)
    assert beyond.detail == derive.DETAIL_BEYOND_35MM
    less = derive.derive_resolution(ResolutionSpec(dpi=2000), "120", ["120"], None, None, "6x6")
    assert less.detail == derive.DETAIL_LESS_THAN_35MM


def test_p35_and_full_detail_minimums() -> None:
    # P35: a 35mm frame at R = (24/25.4 x 4000) x (36/25.4 x 4000) px.
    assert pytest.approx(21.4, rel=0.01) == derive.P35_MP
    # The 6x7 full-detail minimum (Phase 2e test case): ~96.5 MP at
    # 4,000 DPI.
    assert derive.full_detail_mp("120", "6x7") == pytest.approx(96.5, rel=0.01)


def test_derive_resolution_from_pixels_is_exact() -> None:
    resolution = derive.derive_resolution(
        ResolutionSpec(pixels=(4000, 4000)), "120", ["120"], None, None
    )
    assert resolution.mp == 16.0
    assert resolution.confidence == "exact"
    assert resolution.rule == "S1"
    assert resolution.print_size == (8, 10)
    assert resolution.detail == derive.DETAIL_LESS_THAN_35MM  # 16 MP < P35


def test_derive_resolution_depth_from_file_type_and_bit_depth() -> None:
    # D1: baseline JPEG is 8-bit per channel; D2: a stated depth wins
    # for TIFF; no file_type: depth unknown.
    jpeg = derive.derive_resolution(
        ResolutionSpec(pixels=(3000, 2000)), "35mm", ["35mm"], "jpeg", None
    )
    assert (jpeg.depth, jpeg.depth_level) == ("8-bit JPEG", 0)
    tiff16 = derive.derive_resolution(
        ResolutionSpec(pixels=(3000, 2000)), "35mm", ["35mm"], "tiff", 16
    )
    assert (tiff16.depth, tiff16.depth_level) == ("16-bit TIFF", 2)
    unknown_type = derive.derive_resolution(
        ResolutionSpec(pixels=(3000, 2000)), "35mm", ["35mm"], None, None
    )
    assert unknown_type.depth is None and unknown_type.depth_level is None


def test_resolution_uses_variant_pixels_for_frame_size() -> None:
    # The lab publishes exact pixel dimensions per 120 frame size
    # (e.g. Exposure Therapy); they win over the file-size estimate.
    reading16 = [reading(16, date(2026, 12, 1))]
    scan_120 = scan(
        formats=["120"],
        file_type="tiff",
        bit_depth=8,
        resolution={"file_size_mb": 18},
        price=None,
        variants=[
            {"frame_sizes": ["645"], "resolution": {"pixels": [2344, 3200]}, "price": reading16},
            {"frame_sizes": ["6x6"], "resolution": {"pixels": [3152, 3200]}, "price": reading16},
        ],
    )
    six45 = derive.resolution_for(scan_120, "120", "645")
    assert six45.pixels == (2344, 3200)
    assert six45.mp == 2344 * 3200 / 1_000_000
    assert six45.confidence == "exact"
    six6 = derive.resolution_for(scan_120, "120", "6x6")
    assert six6 is not None and six6.pixels == (3152, 3200)
    # Without a frame size, the option-level file-size reading is used.
    plain = derive.resolution_for(scan_120, "120")
    assert plain.mp == 6.0  # 18 MB at 8-bit TIFF: 3 bytes per pixel
    assert plain.confidence == "estimated"


# --- Size rules S1-S8, worked examples from plan 6.5.2 ------------------------


def spec(**measures: object) -> ResolutionSpec:
    return ResolutionSpec.model_validate(measures)


def test_s1_pixels_and_bare_megapixels_are_exact() -> None:
    # 2400 DPI published pixels for 35mm; a bare MP value reads as 3:2.
    exact = derive.derive_resolution(spec(pixels=(3024, 2005)), "35mm", ["35mm"], None, None)
    assert exact.mp == pytest.approx(6.06312)
    assert exact.print_size == (5, 7)  # short side 2005 px < 8x300
    assert exact.online is True
    bare = derive.derive_resolution(spec(megapixels=6.1), "35mm", ["35mm"], None, None)
    assert bare.confidence == "exact"
    assert bare.print_size == (5, 7)  # 2017 x 3025 px, laid out 3:2
    assert bare.effective_dpi == pytest.approx(2016.6 * 25.4 / 24, rel=0.001)


def test_s2_short_side_converts_for_every_frame_size() -> None:
    resolution = derive.derive_resolution(spec(short_side_px=1000), "35mm", ["35mm"], None, None)
    assert resolution.rule == "S2"
    assert resolution.confidence == "converted"
    assert resolution.mp == pytest.approx(1.5)  # 1000 x 1500
    assert resolution.online is False  # 1000 px < 1080
    assert resolution.print_size is None
    # The short side is the side all 120 frames share.
    six6 = derive.derive_resolution(spec(short_side_px=1000), "120", ["120"], None, None)
    assert six6.mp == pytest.approx(1.0)  # 1000 x 1000


def test_s3_dpi_converts_through_frame_mm() -> None:
    resolution = derive.derive_resolution(spec(dpi=2400), "35mm", ["35mm"], None, None)
    assert resolution.rule == "S3"
    assert resolution.confidence == "converted"
    assert resolution.pixels == (3402, 2268)  # 2400 DPI x 36/24 mm
    assert resolution.mp == pytest.approx(7.7, rel=0.01)
    assert resolution.print_size == (5, 7)  # short side 2268 px < 8x300
    assert resolution.effective_dpi == pytest.approx(2400)


def test_s4_estimates_other_frame_shapes_from_the_short_side() -> None:
    # 4492 x 6774 published (a 35mm-shaped size) on an option covering 120.
    six6 = derive.derive_resolution(
        spec(pixels=(4492, 6774)), "120", ["35mm", "120"], None, None, "6x6"
    )
    assert six6.rule == "S4"
    assert six6.confidence == "estimated"
    assert six6.mp == pytest.approx(4492 * 4492 / 1_000_000)  # 20.2 MP
    assert six6.print_size == (11, 14)  # 4492 px fills 14 x 300
    assert six6.detail == derive.DETAIL_LESS_THAN_35MM  # 20.2 MP < P35
    # Same-shape frames fall under S1 instead: 6x9 is 3:2 like 35mm.
    six9 = derive.derive_resolution(
        spec(pixels=(4492, 6774)), "120", ["35mm", "120"], None, None, "6x9"
    )
    assert six9.rule == "S1"
    assert six9.confidence == "exact"
    assert six9.mp == pytest.approx(30.43, rel=0.001)
    assert six9.detail == derive.DETAIL_BEYOND_35MM


def test_s5_long_side_only() -> None:
    converted = derive.derive_resolution(spec(long_side_px=6774), "35mm", ["35mm"], None, None)
    assert converted.rule == "S5"
    assert converted.confidence == "converted"
    assert converted.mp == pytest.approx(6774 * 4516 / 1_000_000)
    assert converted.print_size == (11, 14)  # 4516 px short side
    assert converted.effective_dpi == pytest.approx(4516 * 25.4 / 24, rel=0.001)
    assert converted.detail == derive.DETAIL_FULL
    # On an option that also covers 120, the long side describes the
    # 35mm shape; 6x6 is estimated from its short side.
    estimated = derive.derive_resolution(
        spec(long_side_px=6774), "120", ["35mm", "120"], None, None, "6x6"
    )
    assert estimated.rule == "S5"
    assert estimated.confidence == "estimated"
    assert estimated.mp == pytest.approx((6774 / 1.5) ** 2 / 1_000_000)


def test_s6_tiff_file_size() -> None:
    # Depth unknown: a range of both readings, the lower decides.
    ranged = derive.derive_resolution(spec(file_size_mb=48), "35mm", ["35mm"], "tiff", None)
    assert ranged.rule == "S6"
    assert ranged.confidence == "range"
    assert ranged.mp == 8.0 and ranged.mp_high == 16.0
    assert ranged.print_size == (5, 7)
    assert ranged.print_size_high == (8, 10)
    assert (ranged.depth, ranged.depth_level) == ("TIFF, depth unknown", 1)
    # Depth known: one estimated reading.
    eight_bit = derive.derive_resolution(spec(file_size_mb=48), "35mm", ["35mm"], "tiff", 8)
    assert eight_bit.mp == 16.0 and eight_bit.confidence == "estimated"
    sixteen_bit = derive.derive_resolution(spec(file_size_mb=48), "35mm", ["35mm"], "tiff", 16)
    assert sixteen_bit.mp == 8.0 and sixteen_bit.depth == "16-bit TIFF"


def test_s7_jpeg_and_raw_file_sizes_never_set_size() -> None:
    jpeg = derive.derive_resolution(spec(file_size_mb=20), "35mm", ["35mm"], "jpeg", None)
    assert jpeg.mp is None and jpeg.print_size is None and jpeg.online is None
    assert jpeg.rule == "S7"
    raw = derive.derive_resolution(spec(file_size_mb=20), "35mm", ["35mm"], "raw", None)
    assert raw.mp is None and raw.depth == "raw"


def test_s8_not_published_is_unknown() -> None:
    resolution = derive.derive_resolution(
        spec(not_published="tier name only: High"), "35mm", ["35mm"], None, None
    )
    assert resolution.mp is None
    assert resolution.confidence == "unknown"
    assert resolution.rule == "S8"


# --- Depth rules D1-D5 --------------------------------------------------------


def test_d3_tiff_bytes_per_pixel_decides_depth() -> None:
    pixels = (6774, 4492)  # 30.43 MP
    eight = derive.derive_resolution(
        spec(pixels=pixels, file_size_mb=90), "35mm", ["35mm"], "tiff", None
    )
    assert (eight.depth, eight.depth_level) == ("8-bit TIFF", 1)
    sixteen = derive.derive_resolution(
        spec(pixels=pixels, file_size_mb=180), "35mm", ["35mm"], "tiff", None
    )
    assert (sixteen.depth, sixteen.depth_level) == ("16-bit TIFF", 2)
    # Outside both bands: no depth, plus a warning.
    odd = derive.derive_resolution(
        spec(pixels=pixels, file_size_mb=30), "35mm", ["35mm"], "tiff", None
    )
    assert odd.depth is None
    assert odd.depth_warning is not None and "2.55" not in odd.depth_warning


def test_d4_and_d5_raw_and_tiff_without_depth() -> None:
    raw = derive.derive_resolution(spec(pixels=(3000, 2000)), "35mm", ["35mm"], "raw", None)
    assert (raw.depth, raw.depth_level) == ("raw", 2)
    tiff = derive.derive_resolution(spec(pixels=(3000, 2000)), "35mm", ["35mm"], "tiff", None)
    assert (tiff.depth, tiff.depth_level) == ("TIFF, depth unknown", 1)


# --- Lab cases from the Phase 2c plan -----------------------------------------


def test_west_lab_same_pixels_all_tiers() -> None:
    # West Lab's standard/medium/large tiers all publish 3024x2005 px
    # (6.1 MP); the file size never decides the measures (plan 2c
    # preamble; Phase 2e test case).
    def west(file_type: str, file_size_mb: float) -> RollScan:
        return scan(
            file_type=file_type,
            resolution={"pixels": [3024, 2005], "file_size_mb": file_size_mb},
        )

    for option in (west("jpeg", 1), west("jpeg", 4), west("tiff", 18)):
        resolution = derive.resolution_for(option, "35mm")
        assert resolution.print_size == (5, 7)  # short side 2005 px < 8x300
        assert resolution.online is True
        assert resolution.detail == derive.DETAIL_PARTIAL  # ~2,124 DPI
        assert resolution.confidence == "exact"
    # The TIFF tier's depth comes from D3 (18 MB / 6.06 MP = 2.97 bytes/px).
    assert derive.resolution_for(west("tiff", 18), "35mm").depth == "8-bit TIFF"
    # The bigger tier: 6048x4011 px is 24.3 MP and 145 MB / 24.3 MP =
    # 5.98 bytes/px -> 16-bit.
    xl = derive.resolution_for(
        scan(resolution={"pixels": [6048, 4011], "file_size_mb": 145}, file_type="tiff"), "35mm"
    )
    assert xl.print_size == (11, 14)
    assert xl.depth == "16-bit TIFF"


def test_pink_folder_tiff_depth_from_file_size() -> None:
    # 6774x4492 px with ~90 MB -> 8-bit, ~180 MB -> 16-bit (plan 2c step 1).
    eight = derive.resolution_for(
        scan(
            file_type="tiff",
            resolution={"pixels": [6774, 4492], "file_size_mb": 90},
        ),
        "35mm",
    )
    assert eight.depth == "8-bit TIFF"
    assert eight.print_size == (11, 14)  # 30.4 MP, short side 4492 px
    assert eight.effective_dpi == pytest.approx(4492 * 25.4 / 24, rel=0.001)
    assert eight.detail == derive.DETAIL_FULL
    sixteen = derive.resolution_for(
        scan(
            file_type="tiff",
            resolution={"pixels": [6774, 4492], "file_size_mb": 180},
        ),
        "35mm",
    )
    assert sixteen.depth == "16-bit TIFF"


def test_nice_film_club_120_6x6_estimated_from_the_short_side() -> None:
    # The 4K scan publishes 4492x6774 px (a 35mm-shaped size); for 6x6
    # the short side gives 4492x4492 = 20.2 MP, estimated (Phase 2e test
    # case; plan 2c step 1).
    option = scan(
        formats=["35mm", "120"],
        file_type="tiff",
        resolution={"pixels": [4492, 6774]},
    )
    resolution = derive.resolution_for(option, "120", "6x6")
    assert resolution.rule == "S4"
    assert resolution.confidence == "estimated"
    assert resolution.mp == pytest.approx(20.18, rel=0.001)
    assert resolution.print_size == (11, 14)
    # Estimated from a 35mm size, so the detail measure carries ≈:
    # 20.2 MP is below P35 (21.4 MP) -> less detail than a 35mm scan.
    assert resolution.detail == derive.DETAIL_LESS_THAN_35MM


# --- Phase 2e test cases, against the real lab files (plan 9, Phase 2e) -------


def data_labs() -> list[tuple[str, Lab]]:
    validation = Report()
    city = _load_city(ROOT / "data", validation)
    assert city is not None
    equipment = _load_equipment(ROOT / "data", validation)
    return _load_labs(ROOT / "data" / "labs", city, equipment, validation)


def lab_named(name: str) -> Lab:
    return next(lab for _, lab in data_labs() if lab.name == name)


def test_full_spectrum_6x9_24mp() -> None:
    # Full Spectrum's 4000x6000 px scan on 6x9: prints to 11x14, about
    # 1,800 DPI, "Beyond 35mm" (Phase 2e test case).
    lab = lab_named("Full Spectrum Photo Lab")
    high = next(s for s in lab.roll_scans if s.label.startswith("Dev & Scan, high"))
    resolution = derive.resolution_for(high, "120", "6x9")
    assert resolution.mp == pytest.approx(24.0)
    assert resolution.print_size == (11, 14)
    assert resolution.effective_dpi == pytest.approx(4000 * 25.4 / 56, rel=0.001)
    assert resolution.detail == derive.DETAIL_BEYOND_35MM
    assert resolution.online is True


def test_same_24mp_35mm_vs_6x9() -> None:
    # The same 24 MP scan from 35mm is "Full detail"; from 6x9 it is
    # only "Beyond 35mm" — detail depends on the frame, size doesn't.
    lab = lab_named("Full Spectrum Photo Lab")
    high = next(s for s in lab.roll_scans if s.label.startswith("Dev & Scan, high"))
    mm = derive.resolution_for(high, "35mm")
    assert mm.mp == pytest.approx(24.0)
    assert mm.print_size == (11, 14)  # the same largest print
    assert mm.effective_dpi == pytest.approx(4000 * 25.4 / 24, rel=0.001)
    assert mm.detail == derive.DETAIL_FULL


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
                "resolution": {"pixels": [4000, 4000]},
                "price": [reading(30, date(2026, 12, 1))],
            },
            {
                "frame_sizes": ["6x7", "6x9"],
                "resolution": {"pixels": [5000, 4000]},
                "price": [reading(34, date(2026, 12, 1))],
            },
        ],
    )
    assert derive.scan_price_for(option, "6x7") == 34
    assert derive.scan_price_for(option, "6x6") == 30
    assert derive.scan_price_for(option) == 30  # "any": cheapest variant
    assert derive.scan_price_range(option) == (30, 34)


def test_roll_scans_for_excludes_per_frame_options() -> None:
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
                    "label": "Per frame",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "billing": "per_frame",
                    "price": [reading(1, date(2026, 12, 1))],
                },
            ],
        }
    )
    assert [s.label for s in derive.roll_scans_for(lab, "35mm", "c41")] == ["Low"]


def test_ended_entries_leave_current_quotes() -> None:
    # `ended` marks a discontinued service: the readings stay as history,
    # but the entry no longer quotes.
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {
                    "format": "35mm",
                    "process": "c41",
                    "price": [reading(8, date(2026, 12, 1))],
                    "ended": date(2026, 6, 30),
                }
            ],
            "roll_scans": [
                {
                    "label": "Gone",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "price": [reading(18, date(2026, 12, 1))],
                    "ended": date(2026, 6, 30),
                },
                {
                    "label": "Live",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "price": [reading(20, date(2026, 12, 1))],
                },
            ],
        }
    )
    assert derive.dev_for(lab, "35mm", "c41") is None
    assert [s.label for s in derive.roll_scans_for(lab, "35mm", "c41")] == ["Live"]
    match = derive.match_job(lab, "35mm", "c41", None, "cheapest")
    assert match.can_do and match.total == 20.0

    gone = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Gone",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "price": [reading(18, date(2026, 12, 1))],
                    "ended": date(2026, 6, 30),
                }
            ],
        }
    )
    assert not derive.match_job(gone, "35mm", "c41", None, "cheapest").can_do


def test_price_per_mp() -> None:
    resolution = derive.derive_resolution(
        ResolutionSpec(pixels=(3000, 2000)), "35mm", ["35mm"], None, None
    )
    assert derive.price_per_mp(18, resolution) == pytest.approx(18 / 6)
    assert derive.price_per_mp(18, None) is None
    unknown = derive.derive_resolution(
        ResolutionSpec(not_published="tier name only"), "35mm", ["35mm"], None, None
    )
    assert derive.price_per_mp(18, unknown) is None


# --- Resolution calculator (plan 2.3) ----------------------------------------


def test_print_sizes_at_300_and_200_dpi() -> None:
    assert derive.print_at_dpi((3000, 2000), 300) == (10.0, 2000 / 300)
    # 1200x1800 at 300 dpi is a 4x6 print; at 200 dpi it is 6x9 inches,
    # which still only fits a 5x7 standard size.
    assert derive.largest_standard_print((1200, 1800), 300) == (4, 6)
    assert derive.largest_standard_print((1200, 1800), 200) == (5, 7)


def test_calculator_report_full_form() -> None:
    report = derive.calculator_report(ResolutionSpec(pixels=(4000, 4000)), None, None, "120")
    assert report["megapixels"] == 16.0
    assert report["confidence"] == "exact"
    assert report["online"] is True
    assert report["largest_print"] == (8, 10)
    assert report["effective_dpi"] == pytest.approx(1814.3, rel=0.001)
    assert report["detail"] == derive.DETAIL_LESS_THAN_35MM
    print_300 = cast(dict[str, object], report["print_300dpi"])
    assert print_300["standard"] == (8, 10)


def test_calculator_report_estimated_from_tiff_file_size() -> None:
    report = derive.calculator_report(ResolutionSpec(file_size_mb=18), 8, "tiff", "35mm")
    assert report["megapixels"] == 6.0  # 3 bytes per pixel
    assert report["confidence"] == "estimated"
    assert report["largest_print"] == (5, 7)
    assert report["depth"] == "8-bit TIFF"


def test_calculator_report_tiff_range_without_depth() -> None:
    report = derive.calculator_report(ResolutionSpec(file_size_mb=48), None, "tiff", "35mm")
    assert report["megapixels"] == 8.0
    assert report["megapixels_high"] == 16.0
    assert report["confidence"] == "range"
    assert (report["largest_print"], report["largest_print_high"]) == ((5, 7), (8, 10))


def test_calculator_report_without_size_info() -> None:
    report = derive.calculator_report(
        ResolutionSpec(not_published="tier name only: High"), None, None, "35mm"
    )
    assert report["megapixels"] is None
    assert report["largest_print"] is None
    assert report["detail"] is None
    assert report["online"] is None


# --- Standard quotes (plan 6.5.1) ---------------------------------------------
#
# CRC (data/labs/crc.yaml) is the plan's worked example: with developing
# at $8.50, the 35mm C-41 low-res quote is the separate path, $18.50,
# with a note that the bundle ($18.90) is $0.40 more (plan 6.6).


def crc_lab() -> Lab:
    return Lab.model_validate(
        {
            "name": "CRC",
            "locations": [{"address": "73 Ludlow St", "area": "manhattan"}],
            "developing": [
                {"format": "35mm", "process": "c41", "price": [reading(8.5, date(2026, 12, 8))]}
            ],
            "roll_scans": [
                {
                    "label": "Process + low-res scan (4.5 MB)",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 4.5},
                    "price": [reading(18.9, date(2026, 12, 8))],
                },
                {
                    "label": "Scan only, low-res (4.5 MB)",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": False,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 4.5},
                    "price": [reading(10, date(2026, 12, 8))],
                },
            ],
        }
    )


def test_standard_quotes_crc_worked_example() -> None:
    quotes = derive.standard_quotes(crc_lab(), "35mm", "c41")
    # 4.5 MB JPEG sets no size (S7), so only *cheapest scan, any size*
    # can quote it; uses that need a size have none.
    quote = quotes["cheapest"]
    assert quote is not None
    assert quote.total == 18.5
    assert quote.path == "separate"
    assert quote.dev_part == 8.5
    assert quote.scan_part == 10
    assert not quote.implied
    assert quote.other_total == 18.9  # the bundle, kept for the "cheaper" note
    assert quote.option is not None and quote.option.label == "Scan only, low-res (4.5 MB)"
    assert quote.turnaround is None
    assert quotes["online"] is None
    assert quotes["biggest"] is None


def test_bundle_quote_marks_implied_scan_part() -> None:
    candidates = derive.scan_candidates(crc_lab(), "35mm", "c41")
    bundle = next(q for q in candidates if q.path == "bundle")
    assert bundle.total == 18.9
    assert bundle.dev_part == 8.5
    assert bundle.scan_part == pytest.approx(10.4)
    assert bundle.implied


def test_match_job_cheapest_uses_totals_not_scan_prices() -> None:
    # The bundle's scan price alone ($18.90) is higher than the scan-only
    # option's ($10), but the ranking must use totals either way; and a
    # bundle whose price is lower than dev + separate scan must win.
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {"format": "35mm", "process": "c41", "price": [reading(8.5, date(2026, 12, 8))]}
            ],
            "roll_scans": [
                {
                    "label": "Bundle",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 4.5},
                    "price": [reading(12, date(2026, 12, 8))],
                },
                {
                    "label": "Scan only",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": False,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 4.5},
                    "price": [reading(10, date(2026, 12, 8))],
                },
            ],
        }
    )
    match = derive.match_job(lab, "35mm", "c41", use="cheapest")
    assert match.total == 12  # bundle beats dev 8.50 + scan 10
    assert match.quote is not None and match.quote.path == "bundle"


def test_match_job_biggest_prefers_print_size_over_price() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Cheap small",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 9},  # 3 MP, prints to 4x6
                    "price": [reading(10, date(2026, 12, 8))],
                },
                {
                    "label": "Pricier large",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 48},  # 16 MP, prints to 8x10
                    "price": [reading(20, date(2026, 12, 8))],
                },
            ],
        }
    )
    cheapest = derive.match_job(lab, "35mm", "c41", use="cheapest")
    biggest = derive.match_job(lab, "35mm", "c41", use="biggest")
    assert cheapest.total == 10
    assert biggest.quote is not None and biggest.quote.option is not None
    assert biggest.quote.option.label == "Pricier large"
    assert biggest.total == 20


def test_match_job_biggest_ignores_option_that_fills_no_print() -> None:
    # The 6x6 case: one frame size of an option fills no standard print;
    # it must not win "biggest" (it used to: its unsized rank was the
    # smallest key, so min() picked it). Exposure Therapy, 120 C-41 6x6.
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Basic",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"pixels": [1640, 1665]},
                    "price": [reading(11, date(2026, 12, 8))],
                },
                {
                    "label": "Premium",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"pixels": [3152, 3200]},  # prints to 8x10
                    "price": [reading(16, date(2026, 12, 8))],
                },
            ],
        }
    )
    biggest = derive.match_job(lab, "120", "c41", "6x6", use="biggest")
    assert biggest.quote is not None and biggest.quote.option is not None
    assert biggest.quote.option.label == "Premium"


def test_match_job_biggest_larger_mp_breaks_print_ties() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Medium A",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 25},  # 8.33 MP
                    "price": [reading(20, date(2026, 12, 8))],
                },
                {
                    "label": "Medium B",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 30},  # 10 MP
                    "price": [reading(22, date(2026, 12, 8))],
                },
            ],
        }
    )
    biggest = derive.match_job(lab, "120", "c41", use="biggest")
    assert biggest.quote is not None and biggest.quote.option is not None
    assert biggest.quote.option.label == "Medium B"  # same print, more MP
    assert biggest.total == 22


def test_match_job_prints_use_takes_lowest_total() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "To 5x7",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 33},  # 11 MP, prints to 8x10
                    "price": [reading(20, date(2026, 12, 8))],
                },
                {
                    "label": "To 11x14",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 96},  # 32 MP, prints to 11x14
                    "price": [reading(18, date(2026, 12, 8))],
                },
            ],
        }
    )
    match = derive.match_job(lab, "35mm", "c41", use="prints-8x10")
    assert match.total == 18  # the 11x14 option also fills 8x10 and is cheaper
    assert derive.match_job(lab, "35mm", "c41", use="prints-11x14").total == 18
    assert derive.match_job(lab, "35mm", "c41", use="prints-16x20").can_do is False


def test_match_job_develop_only_needs_a_dev_price() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Scan",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": False,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 12},
                    "price": [reading(10, date(2026, 12, 8))],
                }
            ],
        }
    )
    match = derive.match_job(lab, "35mm", "c41", use="none")
    assert not match.can_do
    # A separate scan without a developing price cannot be quoted either.
    assert not derive.match_job(lab, "35mm", "c41", use="cheapest").can_do


def test_match_job_unknown_includes_dev_without_dev_price() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Scan",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": "unknown",
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 12},
                    "price": [reading(10, date(2026, 12, 8))],
                }
            ],
        }
    )
    match = derive.match_job(lab, "35mm", "c41", use="cheapest")
    assert match.can_do
    assert match.total is None
    assert match.dev_unknown


def test_standard_quotes_unknown_size_use() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "roll_scans": [
                {
                    "label": "Mystery scan",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "price": [reading(15, date(2026, 12, 8))],
                }
            ],
        }
    )
    quotes = derive.standard_quotes(lab, "35mm", "c41")
    assert quotes["online"] is None
    unknown = quotes["cheapest"]
    assert unknown is not None and unknown.total == 15
    # Options with no size qualify for no use except *cheapest, any
    # size* (plan 6.5.1): biggest cannot pick them.
    assert quotes["biggest"] is None
    assert not derive.match_job(lab, "35mm", "c41", use="biggest").can_do


def test_match_job_from_price_propagates() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {
                    "format": "35mm",
                    "process": "c41",
                    "price": [
                        PriceReading(
                            amount=8,
                            kind="from",
                            date=date(2026, 12, 8),
                            source=Source(type="snapshot", ref="notion-labs-2024"),
                        )
                    ],
                }
            ],
            "roll_scans": [
                {
                    "label": "Scan",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": False,
                    "file_type": "jpeg",
                    "resolution": {"file_size_mb": 12},
                    "price": [reading(10, date(2026, 12, 8))],
                }
            ],
        }
    )
    match = derive.match_job(lab, "35mm", "c41", use="cheapest")
    assert match.total == 18
    assert match.kind == "from"


# --- 120 detail grouping (plan 2.1) -------------------------------------------


def detail_group_lab() -> Lab:
    return Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {"format": "120", "process": "c41", "price": [reading(10, date(2026, 12, 8))]}
            ],
            "roll_scans": [
                {
                    "label": "Small",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 33},  # 11 MP on 6x6: 8x10, "Less detail"
                    "price": [reading(20, date(2026, 12, 8))],
                },
                {
                    "label": "Large",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "tiff",
                    "bit_depth": 8,
                    "resolution": {"file_size_mb": 78},  # 26 MP on 6x6: 11x14, "Beyond 35mm"
                    "price": [reading(22, date(2026, 12, 8))],
                },
            ],
        }
    )


def test_quote_for_use_120_detail_grouping() -> None:
    lab = detail_group_lab()
    # The plain prints quote is the cheaper small scan; the grouping's
    # "Keeps 120's extra detail" quote is the cheapest scan that fills
    # the print *and* is at least "Beyond 35mm".
    plain = derive.quote_for_use(lab, "120", "c41", "6x6", "prints-8x10")
    assert plain is not None and plain.option is not None
    assert plain.option.label == "Small"
    assert plain.total == 20  # bundle: dev included
    strict = derive.quote_for_use(lab, "120", "c41", "6x6", "prints-8x10", min_detail_rank=1)
    assert strict is not None and strict.option is not None
    assert strict.option.label == "Large"
    assert strict.total == 22
    # Biggest already prefers the larger print, detail or not.
    assert derive.quote_for_use(
        lab, "120", "c41", "6x6", "biggest", min_detail_rank=1
    ) == derive.quote_for_use(lab, "120", "c41", "6x6", "biggest")


def test_match_job_min_detail_rank() -> None:
    lab = detail_group_lab()
    match = derive.match_job(lab, "120", "c41", "6x6", "prints-8x10", min_detail_rank=1)
    assert match.total == 22
    assert match.quote is not None and match.quote.option is not None
    assert match.quote.option.label == "Large"


def test_match_job_frame_size_selects_variant() -> None:
    lab = Lab.model_validate(
        {
            "name": "L",
            "locations": [{"address": "1 Test St", "area": "north"}],
            "developing": [
                {"format": "120", "process": "c41", "price": [reading(10, date(2026, 12, 8))]}
            ],
            "roll_scans": [
                {
                    "label": "Large",
                    "formats": ["120"],
                    "processes": ["c41"],
                    "includes_dev": False,
                    "file_type": "tiff",
                    "bit_depth": 16,
                    "resolution": {"file_size_mb": 50},
                    "price": None,
                    "variants": [
                        {"frame_sizes": ["645", "6x6"], "price": [reading(30, date(2026, 12, 8))]},
                        {"frame_sizes": ["6x7", "6x9"], "price": [reading(34, date(2026, 12, 8))]},
                    ],
                }
            ],
        }
    )
    match = derive.match_job(lab, "120", "c41", frame_size="6x7")
    assert match.total == 44
    # A frame size no variant covers cannot be quoted.
    assert not derive.match_job(lab, "120", "c41", frame_size="6x12").can_do
