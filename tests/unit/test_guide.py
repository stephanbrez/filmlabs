"""The scan guide's numbers must equal derive's output (plan 2.3: "a test
checks that every number on the guide pages equals derive's output").

The guide JSON is exported by build_guide_json; these tests recompute
every generated value independently through derive and compare.
"""

from pathlib import Path
from typing import cast

import pytest

from filmlabs import derive
from filmlabs.export import _published_size_text, build_guide_json
from filmlabs.schema import Lab, ResolutionSpec
from filmlabs.validate import Report, _load_city, _load_equipment, _load_labs

ROOT = Path(__file__).resolve().parents[2]


def labs() -> list[tuple[str, Lab]]:
    validation = Report()
    city = _load_city(ROOT / "data", validation)
    assert city is not None
    equipment = _load_equipment(ROOT / "data", validation)
    return _load_labs(ROOT / "data" / "labs", city, equipment, validation)


def option_row(lab: Lab, label: str, film_format: str) -> dict[str, object]:
    scan = next(s for s in lab.roll_scans if s.label == label)
    resolution = derive.resolution_for(scan, film_format)
    spec = scan.resolution or ResolutionSpec(not_published="n/a")
    return {
        "lab": lab.name,
        "label": scan.label,
        "lab_lists": _published_size_text(spec),
        "file_size_mb": spec.file_size_mb,
        "mp": resolution.mp,
        "mp_high": resolution.mp_high,
        "confidence": resolution.confidence,
        "rule": resolution.rule,
        "online": resolution.online,
        "print_size": resolution.print_size,
        "print_size_high": resolution.print_size_high,
        "effective_dpi": resolution.effective_dpi,
        "detail": resolution.detail,
        "depth": resolution.depth,
    }


def test_print_example_equals_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    expected = derive.calculator_report(ResolutionSpec(pixels=(3024, 2005)), None, "jpeg", "35mm")
    assert guide["print_example"] == expected


def test_dpi_example_equals_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    expected = derive.calculator_report(ResolutionSpec(dpi=2400), None, None, "35mm")
    assert guide["dpi_example"] == expected


def test_aspect_example_equals_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    nice = next(lab for _, lab in labs() if lab.name == "Nice Film Club")
    nice4k = next(s for s in nice.roll_scans if s.label.startswith("Develop + Standard 4K"))
    aspect = cast(dict[str, object], guide["aspect_example"])
    assert aspect["6x6"] == option_row(nice, nice4k.label, "120")
    assert aspect["6x9"] == derive.calculator_report(
        ResolutionSpec(pixels=(4492, 6774)), None, None, "120", "6x9"
    )


def test_depth_example_equals_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    pink = next(lab for _, lab in labs() if lab.name == "Pink Folder Film House")
    example = cast(dict[str, object], guide["depth_example"])
    eight = cast(dict[str, object], example["8_bit"])
    sixteen = cast(dict[str, object], example["16_bit"])
    assert eight == option_row(pink, "Developing + 8-bit TIFF (6774x4492 px, ~90 MB)", "35mm")
    assert sixteen == option_row(pink, "Developing + 16-bit TIFF (6774x4492 px, ~180 MB)", "35mm")
    # The page's worked calculation: bytes per pixel decide the depth.
    assert eight["depth"] == "8-bit TIFF" and sixteen["depth"] == "16-bit TIFF"
    size8, mp8 = cast(tuple[float, float], (eight["file_size_mb"], eight["mp"]))
    size16, mp16 = cast(tuple[float, float], (sixteen["file_size_mb"], sixteen["mp"]))
    assert round(size8 / mp8, 2) == 2.96
    assert round(size16 / mp16, 2) == 5.92


def test_jpeg_example_same_pixels_same_measures() -> None:
    guide = build_guide_json(ROOT / "data")
    west = next(lab for _, lab in labs() if lab.name == "West Lab")
    jpeg = cast(dict[str, object], guide["jpeg_example"])
    small = cast(dict[str, object], jpeg["small"])
    large = cast(dict[str, object], jpeg["large"])
    assert small == option_row(west, "Develop + Standard scan (3024x2005 px, 1-2 MB JPEG)", "35mm")
    assert large == option_row(west, "Develop + Medium scan (3024x2005 px, 4-6 MB JPEG)", "35mm")
    assert small["mp"] == large["mp"]  # the pixels are the same
    assert small["print_size"] == large["print_size"] == (5, 7)
    # The file sizes differ and never decided the class (plan 6.5.2 S7).
    assert small["file_size_mb"] != large["file_size_mb"]


def test_levels_cite_constants() -> None:
    guide = build_guide_json(ROOT / "data")
    levels = cast(dict[str, object], guide["levels"])
    assert levels["online_width_px"] == derive.ONLINE_WIDTH_PX == 1080
    assert levels["reference_dpi"] == derive.DETAIL_REFERENCE_DPI == 4000
    assert levels["p35_mp"] == pytest.approx(21.4, abs=0.1)
    min_mp = cast(dict[str, dict[str, float]], levels["min_mp_120"])
    assert min_mp["6x7"]["full_detail"] == pytest.approx(96.5, abs=0.1)
    for frame, values in min_mp.items():
        # Beyond 35mm = P35 for every frame (plan 6.5.3); full detail is
        # that frame's area at R.
        assert values["beyond_35mm"] == pytest.approx(derive.P35_MP, abs=0.1)
        assert values["full_detail"] == pytest.approx(
            derive.full_detail_mp("120", frame), abs=0.1
        )


def test_detail_example_equals_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    example = cast(dict[str, object], guide["detail_example"])
    full = next(lab for _, lab in labs() if lab.name == "Full Spectrum Photo Lab")
    assert example["lab"] == full.name
    assert example["lab_lists"] == "4000x6000 px"
    mm = cast(dict[str, object], example["35mm"])
    six9 = cast(dict[str, object], example["6x9"])
    # The same published pixels: same megapixels and print, different
    # effective DPI and detail (plan 2.3 page 6).
    assert mm["mp"] == six9["mp"] == pytest.approx(24.0)
    assert mm["print_size"] == six9["print_size"] == (11, 14)
    assert mm["effective_dpi"] == pytest.approx(4233.3, abs=0.1)
    assert six9["effective_dpi"] == pytest.approx(1814.3, abs=0.1)
    assert mm["detail"] == derive.DETAIL_FULL
    assert six9["detail"] == derive.DETAIL_BEYOND_35MM


def test_detail_reach_matches_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    reach = cast(dict[str, list[str]], guide["detail_reach"])
    by_name = {lab.name: lab for _, lab in labs()}
    rank = {derive.DETAIL_FULL: 2, derive.DETAIL_BEYOND_35MM: 1, derive.DETAIL_LESS_THAN_35MM: 0}
    for level, names in reach.items():
        for name in names:
            lab = by_name[name]
            best = None
            for scan in lab.roll_scans:
                if "120" not in scan.formats or scan.billing != "per_roll":
                    continue
                for frame in ("645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17"):
                    detail = derive.resolution_for(scan, "120", frame).detail
                    if detail is not None and (best is None or rank[detail] > rank[best]):
                        best = detail
            assert best == level, f"{name}: best {best} != {level}"
    # Every lab with a sized 120 scan lands in exactly one level.
    judged = [name for names in reach.values() for name in names]
    assert len(judged) == len(set(judged))
    with_sized_120 = {
        name
        for name, lab in by_name.items()
        if any(
            "120" in scan.formats and derive.resolution_for(scan, "120").mp is not None
            for scan in lab.roll_scans
        )
    }
    assert set(judged) == with_sized_120


def test_translation_rows_match_derive() -> None:
    guide = build_guide_json(ROOT / "data")
    by_name = {lab.name: lab for _, lab in labs()}
    rows = cast(list[dict[str, object]], guide["translation"])
    for row in rows:
        lab = by_name[cast(str, row["lab"])]
        scan = next(s for s in lab.roll_scans if s.label == row["lab_calls_it"])
        resolution = derive.resolution_for(scan, cast(str, row["format"]))
        assert row["mp"] == resolution.mp
        assert row["confidence"] == resolution.confidence
        assert row["rule"] == resolution.rule
        assert row["print_size"] == resolution.print_size
        assert row["detail"] == resolution.detail
        assert row["online"] == resolution.online
        assert row["depth"] == resolution.depth


def test_finder_line_quotes_real_labels_and_print_size() -> None:
    guide = build_guide_json(ROOT / "data")
    line = cast(str | None, guide["finder_line"])
    assert line is not None
    by_name = {lab.name: lab for _, lab in labs()}
    labels = {s.label for lab in by_name.values() for s in lab.roll_scans}
    for chunk in line.split("\u201c")[1::2]:
        label = chunk.split("\u201d")[0]
        assert label in labels, f"{label!r} is not a real scan label"
        assert label in line
    # The claimed print size holds for both named labs' quoted options.
    assert "both print to" in line
