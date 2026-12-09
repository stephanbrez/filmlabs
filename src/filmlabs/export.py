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
from .schema import City, EquipmentEntry, Lab
from .validate import Report, _load_city, _load_equipment, _load_labs

# The job space the parity check covers: the finder's pickers (plan 2.1).
PARITY_FRAME_SIZES = ("645", "6x6", "6x7", "6x9")
PARITY_SCAN_CHOICES = ("none", "cheapest", "best", ">=S", ">=M", ">=L", ">=XL")
PARITY_PROCESSES = ("c41", "bw", "e6")


def enumerate_jobs() -> list[tuple[str, str | None, str, str]]:
    """Every (format, frame size, process, scan choice) the finder can ask."""
    jobs: list[tuple[str, str | None, str, str]] = []
    for film_format in ("35mm", "120"):
        frame_sizes = [None] if film_format == "35mm" else [None, *PARITY_FRAME_SIZES]
        for frame_size in frame_sizes:
            for process in PARITY_PROCESSES:
                for scan in PARITY_SCAN_CHOICES:
                    jobs.append((film_format, frame_size, process, scan))
    return jobs


def job_key(film_format: str, frame_size: str | None, process: str, scan: str) -> str:
    return f"{film_format}|{frame_size or 'any'}|{process}|{scan}"


def _match_row(
    lab: Lab, film_format: str, frame_size: str | None, process: str, scan: str
) -> dict[str, object]:
    match = derive.match_job(lab, film_format, process, frame_size, scan)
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
