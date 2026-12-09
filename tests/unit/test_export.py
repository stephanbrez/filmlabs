"""Tests for the site JSON export."""

import json
from pathlib import Path
from typing import cast

import pytest

from filmlabs.export import build_site_json

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def test_export_shape() -> None:
    data = build_site_json(FIXTURES)
    assert set(data) == {"city", "equipment", "labs", "guide"}
    city = cast(dict[str, object], data["city"])
    assert city["areas"]
    labs = cast(list[dict[str, object]], data["labs"])
    assert labs
    slugs = {lab["slug"] for lab in labs}
    assert slugs == {"valid-lab"}
    # Price readings serialise as JSON values (dates become ISO strings).
    readings = cast(list[dict[str, object]], labs[0]["developing"])[0]["price"]
    assert json.loads(json.dumps(readings)) == readings
    assert isinstance(cast(list[dict[str, object]], readings)[0]["date"], str)


def test_export_fails_on_broken_data(tmp_path: Path) -> None:
    (tmp_path / "city.yaml").write_text("name: X\n")
    with pytest.raises(ValueError, match="validation failed"):
        build_site_json(tmp_path)


def test_json_schema_export(tmp_path: Path) -> None:
    from filmlabs.export import build_json_schema, export_schema

    schema = build_json_schema()
    assert schema["title"] == "filmlabs lab file"
    properties = cast(dict[str, object], schema["properties"])
    assert "roll_scans" in properties
    out = tmp_path / "schema.json"
    export_schema(out)
    assert json.loads(out.read_text(encoding="utf-8")) == schema
