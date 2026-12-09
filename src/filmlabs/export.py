"""Export validated data as the site JSON (plan section 5, export.py).

Reads city.yaml, equipment.yaml and data/labs/*.yaml exactly like
:func:`validate_all` does (shorthand expansion + strict validation) and
writes one JSON file the Astro build imports. The site never sees YAML;
all calculated values (totals, size classes, open-now) are derived in
the browser from this file.
"""

from __future__ import annotations

import json
from pathlib import Path

from .schema import Lab
from .validate import Report, _load_city, _load_equipment, _load_labs


def build_site_json(data_dir: Path) -> dict[str, object]:
    """Load and validate everything, return the site JSON structure.

    Raises ValueError with the validation report when anything fails,
    so a bad data file can never reach the site build.
    """
    report = Report()
    city = _load_city(data_dir, report)
    equipment = _load_equipment(data_dir, report)
    labs: list[tuple[str, Lab]] = []
    if city is not None:
        labs = _load_labs(data_dir / "labs", city, equipment, report)
    if not report.ok or city is None:
        raise ValueError("data validation failed:\n" + "\n".join(report.errors))
    return {
        "city": city.model_dump(mode="json"),
        "equipment": [e.model_dump(mode="json") for e in equipment.values()],
        "labs": [{"slug": slug, **lab.model_dump(mode="json")} for slug, lab in labs],
    }


def export_site(data_dir: Path, out: Path) -> None:
    """Write the site JSON to ``out``."""
    data = build_site_json(data_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
