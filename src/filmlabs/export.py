"""Export validated data as the site JSON (plan section 5, export.py).

Reads city.yaml, equipment.yaml and data/labs/*.yaml exactly like
:func:`validate_all` does (shorthand expansion + strict validation) and
writes one JSON file the Astro build imports. The site never sees YAML;
all calculated values (totals, size classes, open-now) are derived in
the browser from this file.

Also writes quotes.json: the Python reference's standard-quote totals
for every lab and job (plan 6.5.1). The site's vitest parity test checks
its matchJob against it; quotes are never stored with the data and the
file is a test fixture, not site input.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from . import derive
from .schema import City, EquipmentEntry, Lab, ResolutionSpec, RollScan
from .validate import Report, _load_city, _load_equipment, _load_labs

# The job space the parity check covers: the finder's pickers (plan 2.1).
PARITY_FRAME_SIZES = ("645", "6x6", "6x7", "6x9")
PARITY_SCAN_USES = ("none", *derive.ALL_SCAN_USES)
PARITY_PROCESSES = ("c41", "bw", "e6")


def enumerate_jobs() -> list[tuple[str, str | None, str, str]]:
    """Every (format, frame size, process, scan use) the finder can ask."""
    jobs: list[tuple[str, str | None, str, str]] = []
    for film_format in ("35mm", "120"):
        frame_sizes = [None] if film_format == "35mm" else [None, *PARITY_FRAME_SIZES]
        for frame_size in frame_sizes:
            for process in PARITY_PROCESSES:
                for use in PARITY_SCAN_USES:
                    jobs.append((film_format, frame_size, process, use))
    return jobs


def job_key(film_format: str, frame_size: str | None, process: str, use: str) -> str:
    return f"{film_format}|{frame_size or 'any'}|{process}|{use}"


def _match_row(
    lab: Lab, film_format: str, frame_size: str | None, process: str, use: str
) -> dict[str, object]:
    match = derive.match_job(lab, film_format, process, frame_size, use)
    quote = match.quote
    return {
        "canDo": match.can_do,
        "total": match.total,
        "kind": match.kind,
        "devUnknown": match.dev_unknown,
        "dev": match.dev,
        # dev_only rows carry no scan; the site's JobMatch has no scan match
        "path": quote.path if quote and quote.path != "dev_only" else None,
        "implied": bool(quote and quote.implied),
        "scanLabel": quote.option.label if quote and quote.option else None,
    }


def _load_everything(
    data_dir: Path,
) -> tuple[City, dict[str, EquipmentEntry], list[tuple[str, Lab]]]:
    report = Report()
    city = _load_city(data_dir, report)
    equipment = _load_equipment(data_dir, report)
    labs: list[tuple[str, Lab]] = []
    if city is not None:
        labs = _load_labs(data_dir / "labs", city, equipment, report)
    if not report.ok or city is None:
        raise ValueError("data validation failed:\n" + "\n".join(report.errors))
    return city, equipment, labs


def build_site_json(data_dir: Path) -> dict[str, object]:
    """Load and validate everything, return the site JSON structure.

    Raises ValueError with the validation report when anything fails,
    so a bad data file can never reach the site build.
    """
    city, equipment, labs = _load_everything(data_dir)
    return {
        "city": city.model_dump(mode="json"),
        "equipment": [e.model_dump(mode="json") for e in equipment.values()],
        "labs": [{"slug": slug, **lab.model_dump(mode="json")} for slug, lab in labs],
        "guide": build_guide_json(data_dir),
    }


def build_quotes_json(data_dir: Path) -> dict[str, object]:
    """The Python reference's match_job result for every lab and job.

    A test fixture for the site's parity test, never site input.
    """
    _, _, labs = _load_everything(data_dir)
    jobs = [job_key(*job) for job in enumerate_jobs()]
    out: dict[str, object] = {"jobs": jobs, "labs": {}}
    lab_rows = cast(dict[str, object], out["labs"])
    for slug, lab in labs:
        rows: dict[str, object] = {}
        for job in enumerate_jobs():
            rows[job_key(*job)] = _match_row(lab, *job)
        lab_rows[slug] = rows
    return out


def _published_size_text(spec: ResolutionSpec) -> str:
    """What the lab publishes, in its own units (plan 2.2 "Lab lists")."""
    if spec.pixels is not None:
        return f"{spec.pixels[0]}x{spec.pixels[1]} px"
    if spec.megapixels is not None:
        return f"{spec.megapixels:g} MP"
    if spec.short_side_px is not None:
        return f"{spec.short_side_px} px short side"
    if spec.long_side_px is not None:
        return f"{spec.long_side_px} px long side"
    if spec.dpi is not None:
        return f"{spec.dpi:g} DPI"
    if spec.file_size_mb is not None:
        return f"{spec.file_size_mb:g} MB"
    return spec.not_published or "nothing measurable"


def _translation_rows(labs: list[tuple[str, Lab]]) -> list[dict[str, object]]:
    """The lab translation table (plan 2.3 page 5): every lab's own scan
    names against our measures, generated from the lab files."""
    rows: list[dict[str, object]] = []
    for slug, lab in labs:
        for scan in lab.roll_scans:
            for film_format in scan.formats:
                resolution = derive.resolution_for(scan, film_format)
                rows.append(
                    {
                        "lab": lab.name,
                        "slug": slug,
                        "lab_calls_it": scan.label,
                        "format": film_format,
                        "lab_lists": _published_size_text(
                            scan.resolution or ResolutionSpec(not_published="n/a")
                        ),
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
                )
    return rows


def _res_summary(resolution: derive.Resolution) -> dict[str, object]:
    """The measures of one resolution, as the guide shows them."""
    return {
        "mp": resolution.mp,
        "mp_high": resolution.mp_high,
        "confidence": resolution.confidence,
        "online": resolution.online,
        "print_size": resolution.print_size,
        "effective_dpi": round(resolution.effective_dpi, 1)
        if resolution.effective_dpi is not None
        else None,
        "detail": resolution.detail,
        "depth": resolution.depth,
    }


def _detail_example(labs: list[tuple[str, Lab]]) -> dict[str, object] | None:
    """Page 6's worked example (plan 2.3): the same published pixel
    dimensions from 35mm and from 6x9 — same megapixels, same print,
    different detail. Prefers Full Spectrum's 4000x6000 px scan (the
    plan's test case) when this city's data has it; None otherwise."""
    candidates: list[tuple[str, RollScan]] = []
    for _, lab in labs:
        for scan in lab.roll_scans:
            if (
                "35mm" in scan.formats
                and "120" in scan.formats
                and scan.resolution is not None
                and list(scan.resolution.pixels or []) == [4000, 6000]
            ):
                candidates.append((lab.name, scan))
    if not candidates:
        return None
    name, scan = next(
        ((n, s) for n, s in candidates if n == "Full Spectrum Photo Lab"), candidates[0]
    )
    return {
        "lab": name,
        "label": scan.label,
        "lab_lists": _published_size_text(scan.resolution or ResolutionSpec(not_published="n/a")),
        "35mm": _res_summary(derive.resolution_for(scan, "35mm")),
        "6x9": _res_summary(derive.resolution_for(scan, "120", "6x9")),
    }


def _detail_reach(labs: list[tuple[str, Lab]]) -> dict[str, list[str]]:
    """Page 6 (plan 2.3): which labs reach each 120 detail level, from
    the data. A lab lands in the highest level any of its 120 scans
    reaches; labs with no sized 120 scan are not judged."""
    reach: dict[str, list[str]] = {
        "Full detail": [],
        "Beyond 35mm": [],
        "Less detail than a 35mm scan": [],
    }
    rank = {derive.DETAIL_FULL: 2, derive.DETAIL_BEYOND_35MM: 1, derive.DETAIL_LESS_THAN_35MM: 0}
    for _, lab in labs:
        best: str | None = None
        for scan in lab.roll_scans:
            if "120" not in scan.formats or scan.billing != "per_roll":
                continue
            for frame in ("645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17"):
                detail = derive.resolution_for(scan, "120", frame).detail
                if detail is not None and (best is None or rank[detail] > rank[best]):
                    best = detail
        if best is not None:
            reach[best].append(lab.name)
    return reach


def _finder_line(labs: list[tuple[str, Lab]]) -> str | None:
    """The line under the finder title (plan 2.3): two labs whose own
    scan names differ but reach the same print size, generated from the
    data. None when fewer than two sized options exist."""
    by_print: dict[tuple[int, int], list[tuple[str, str]]] = {}
    for _, lab in labs:
        for scan in lab.roll_scans:
            resolution = derive.resolution_for(scan, "35mm")
            if resolution.print_size is not None and resolution.confidence != derive.UNKNOWN:
                by_print.setdefault(resolution.print_size, []).append((lab.name, scan.label))
    # Most common print size first: the line should name a size several
    # labs land on with differently named scans.
    size, entries = max(by_print.items(), key=lambda item: len(item[1]), default=(None, []))
    if size is None or len(entries) < 2:
        return None
    (name1, label1), (name2, label2) = entries[0], entries[1]
    labels = [label for _, label in entries[:3]]
    listed = ", ".join(f"\u201c{label}\u201d" for label in labels[:-1])
    listed += f" or \u201c{labels[-1]}\u201d"
    return (
        f"Labs call their scans {listed}. We work out what each one can actually "
        f"do, so {name1}\u2019s \u201c{label1}\u201d and {name2}\u2019s "
        f"\u201c{label2}\u201d both print to {derive.PRINT_LABEL[size]}."
    )


def build_guide_json(data_dir: Path) -> dict[str, object]:
    """Everything the scan guide pages show that comes from the data
    (plan 2.3). Every number is derive's output; tests/unit/test_guide.py
    recomputes each one and asserts equality."""
    _, _, labs = _load_everything(data_dir)

    def lab_named(name: str) -> Lab | None:
        return next((lab for _, lab in labs if lab.name == name), None)

    def scan_by_label(lab: Lab, label: str) -> RollScan:
        return next(s for s in lab.roll_scans if s.label == label)

    def option_row(lab: Lab, scan: RollScan, film_format: str) -> dict[str, object]:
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

    # The 6.5.3 constants and the minimum megapixels per 120 frame size
    # for each detail level (plan 2.3 page 6), for the guide's text.
    min_mp = {
        frame: {
            "beyond_35mm": round(derive.P35_MP, 1),
            "full_detail": round(derive.full_detail_mp("120", frame) or 0.0, 1),
        }
        for frame in ("645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17")
    }
    guide: dict[str, object] = {
        # Page 1: what you can print from each measure (worked calculation).
        "print_example": derive.calculator_report(
            ResolutionSpec(pixels=(3024, 2005)), None, "jpeg", "35mm"
        ),
        # Page 2: how each unit converts (worked calculations).
        "dpi_example": derive.calculator_report(ResolutionSpec(dpi=2400), None, None, "35mm"),
        # Page 5: the translation table.
        "translation": _translation_rows(labs),
        # Finder line under the title (plan 2.3).
        "finder_line": _finder_line(labs),
        # Page 6 (120 detail): the same published pixels from 35mm and
        # 6x9 (worked example), plus which labs reach each 120 level.
        "detail_example": _detail_example(labs),
        "detail_reach": _detail_reach(labs),
        # The 6.5.3 levels with their sources (plan 2.3 rule: cited).
        "levels": {
            "online_width_px": derive.ONLINE_WIDTH_PX,
            "reference_dpi": derive.DETAIL_REFERENCE_DPI,
            "p35_mp": round(derive.P35_MP, 1),
            "min_mp_120": min_mp,
        },
    }

    # Lab examples (pages 2-4), only when this city's data has the labs:
    # a fresh fork starts from examples/example-city without them.
    west = lab_named("West Lab")
    pink = lab_named("Pink Folder Film House")
    nice = lab_named("Nice Film Club")
    if nice is not None:
        nice4k = scan_by_label(nice, "Develop + Standard 4K scan (4492x6774 px, JPEG + TIFF)")
        # "4K" on two frame sizes (page 2): same published pixels.
        guide["aspect_example"] = {
            "6x6": option_row(nice, nice4k, "120"),
            "6x9": derive.calculator_report(
                ResolutionSpec(pixels=(4492, 6774)), None, None, "120", "6x9"
            ),
        }
    if pink is not None:
        pink8 = scan_by_label(pink, "Developing + 8-bit TIFF (6774x4492 px, ~90 MB)")
        pink16 = scan_by_label(pink, "Developing + 16-bit TIFF (6774x4492 px, ~180 MB)")
        # Bit depth (page 3): TIFFs differing only in file size (D3).
        guide["depth_example"] = {
            "8_bit": option_row(pink, pink8, "35mm"),
            "16_bit": option_row(pink, pink16, "35mm"),
        }
    if west is not None:
        west_std = scan_by_label(west, "Develop + Standard scan (3024x2005 px, 1-2 MB JPEG)")
        west_med = scan_by_label(west, "Develop + Medium scan (3024x2005 px, 4-6 MB JPEG)")
        # Why file size misleads (page 4): same pixels, different files (S7).
        guide["jpeg_example"] = {
            "small": option_row(west, west_std, "35mm"),
            "large": option_row(west, west_med, "35mm"),
        }
    return guide


def export_site(data_dir: Path, out: Path) -> None:
    """Write the site JSON to ``out``."""
    data = build_site_json(data_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def export_quotes(data_dir: Path, out: Path) -> None:
    """Write the quote parity fixture to ``out``."""
    data = build_quotes_json(data_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_json_schema() -> dict[str, object]:
    """The JSON Schema of a lab file (plan 7): editor autocomplete."""
    schema: dict[str, object] = Lab.model_json_schema()
    schema["title"] = "filmlabs lab file"
    return schema


def export_schema(out: Path) -> None:
    """Write the JSON Schema to ``out``."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build_json_schema(), indent=2) + "\n", encoding="utf-8")
