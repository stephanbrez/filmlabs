"""Tests for the site JSON export."""

import json
from pathlib import Path

import pytest

from filmlabs.export import build_site_json

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def test_export_shape() -> None:
    data = build_site_json(FIXTURES)
    assert set(data) == {"city", "equipment", "labs"}
    city = data["city"]
    assert isinstance(city, dict)
    assert city["areas"]  # type: ignore[index]
    labs = data["labs"]
    assert isinstance(labs, list) and labs
    slugs = {lab["slug"] for lab in labs}  # type: ignore[index]
    assert slugs == {"valid-lab"}
    # Price readings serialise as JSON values (dates become ISO strings).
    lab = labs[0]
    readings = lab["developing"][0]["price"]  # type: ignore[index]
    assert json.loads(json.dumps(readings)) == readings
    assert isinstance(readings[0]["date"], str)  # type: ignore[index]


def test_export_fails_on_broken_data(tmp_path: Path) -> None:
    (tmp_path / "city.yaml").write_text("name: X\n")
    with pytest.raises(ValueError, match="validation failed"):
        build_site_json(tmp_path)
