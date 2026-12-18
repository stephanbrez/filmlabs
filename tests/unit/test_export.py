"""Tests for the site JSON export."""

import datetime as dt
import json
import shutil
import sqlite3
import statistics
from pathlib import Path
from typing import cast

import pytest

from filmlabs.derive import match_job
from filmlabs.export import _lab_at, _load_everything, build_price_index, build_site_json

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def test_export_shape() -> None:
    data = build_site_json(FIXTURES)
    assert set(data) == {"city", "equipment", "labs", "guide", "price_index"}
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


def test_sqlite_export(tmp_path: Path) -> None:
    from filmlabs.export import export_sqlite

    db = tmp_path / "filmlabs.db"
    export_sqlite(FIXTURES, db)
    conn = sqlite3.connect(db)
    try:
        meta = conn.execute("SELECT licence, site_url FROM meta").fetchone()
        assert meta == ("CC BY 4.0", "https://testcity.example.org")
        assert conn.execute("SELECT COUNT(*) FROM labs").fetchone()[0] == 1
        row = conn.execute(
            "SELECT name, status, website, email, instagram, minimum_charge,"
            " last_verified FROM labs WHERE slug = 'valid-lab'"
        ).fetchone()
        assert row == (
            "Valid Lab",
            "open",
            "https://validlab.example.com",
            "hi@validlab.example.com",
            "validlab",
            5,
            "2026-12-01",
        )
        # The JSON data column is the full lab, same shape as labs.json.
        data = json.loads(
            conn.execute("SELECT data FROM labs WHERE slug = 'valid-lab'").fetchone()[0]
        )
        assert data["slug"] == "valid-lab"
        assert data["roll_scans"][0]["label"] == "Standard"
        assert data["specialty_scans"][0]["label"] == "Drum scan"
        assert conn.execute(
            "SELECT lab_slug, address, area, lat, phone, hours_verified FROM locations"
        ).fetchall() == [
            (
                "valid-lab",
                "1 Test St, Example City, EC 00001",
                "north",
                41.0,
                "+12125550100",
                "2026-12-01",
            )
        ]
        assert conn.execute("SELECT id, name FROM equipment ORDER BY id").fetchall() == [
            ("example-dip-dunk", "Example dip & dunk line"),
            ("example-drum-scanner", "Example Drum Scanner"),
            ("example-minilab-scanner", "Example Minilab Scanner"),
        ]
    finally:
        conn.close()


def test_price_index_single_month() -> None:
    index = build_price_index(FIXTURES)
    assert index["job"] == "35mm C-41 · develop + online-level scan"
    months = cast(list[str], index["months"])
    assert months == sorted(months)
    assert months[-1] <= dt.date.today().strftime("%Y-%m")
    for series in (index["totals"], index["dev_totals"], index["labs"]):
        assert len(cast(list[object], series)) == len(months)
    # Last month is the current one: the value is the median of the
    # totals match_job gives for the labs as they are now.
    _, _, labs = _load_everything(FIXTURES)
    totals = [
        match.total
        for _, lab in labs
        if (match := match_job(lab, "35mm", "c41", None, "online")).can_do
        and match.total is not None
    ]
    assert cast(list[object], index["totals"])[-1] == statistics.median(totals)


def test_price_index_drops_later_readings(tmp_path: Path) -> None:
    # Two readings two months apart: earlier months must price the lab
    # with the readings it had then, so the December scan price cannot
    # leak into October.
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    (tmp_path / "labs" / "valid-lab.yaml").write_text(
        """
name: Valid Lab
status: open
locations:
  - address: 1 Test St, Example City, EC 00001
    area: north
prices_as_of:
  date: 2026-12-01
  source: { type: website, url: https://validlab.example.com/prices }
developing:
  - format: 35mm
    process: c41
    price:
      - amount: 8
        date: 2026-12-01
        source: { type: website, url: https://validlab.example.com/prices }
      - amount: 7
        date: 2026-10-01
        source: { type: website, url: https://validlab.example.com/prices }
roll_scans:
  - label: Standard
    formats: [35mm]
    processes: [c41]
    includes_dev: true
    resolution: { pixels: [3000, 2000] }
    price:
      - amount: 18
        date: 2026-12-01
        source: { type: website, url: https://validlab.example.com/prices }
""",
        encoding="utf-8",
    )
    index = build_price_index(tmp_path)
    assert cast(list[str], index["months"]) == ["2026-10", "2026-11", "2026-12"]
    # The scan only has a December reading: no online total before it.
    assert cast(list[object], index["totals"]) == [None, None, 18.0]
    assert cast(list[object], index["dev_totals"]) == [7.0, 7.0, 8.0]
    assert cast(list[object], index["labs"]) == [0, 0, 1]
    _, _, labs = _load_everything(tmp_path)
    assert not _lab_at(labs[0][1], dt.date(2026, 9, 30)).developing


def test_price_index_drops_ended_services(tmp_path: Path) -> None:
    # `ended` ends the entry at that date: the November month must not
    # quote it, even though an October reading would still cover it.
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    (tmp_path / "labs" / "valid-lab.yaml").write_text(
        """
name: Valid Lab
status: open
locations:
  - address: 1 Test St, Example City, EC 00001
    area: north
prices_as_of:
  date: 2026-10-01
  source: { type: website, url: https://validlab.example.com/prices }
roll_scans:
  - label: Standard
    formats: [35mm]
    processes: [c41]
    includes_dev: true
    resolution: { pixels: [3000, 2000] }
    ended: 2026-11-30
    price:
      - amount: 19
        date: 2026-12-01
        source: { type: website, url: https://validlab.example.com/prices }
      - amount: 18
        date: 2026-10-01
        source: { type: website, url: https://validlab.example.com/prices }
""",
        encoding="utf-8",
    )
    index = build_price_index(tmp_path)
    assert cast(list[str], index["months"]) == ["2026-10", "2026-11", "2026-12"]
    assert cast(list[object], index["totals"]) == [18.0, None, None]
    assert cast(list[object], index["labs"]) == [1, 0, 0]


def test_equipment_best_scan_matches_derive() -> None:
    # Equipment page (Phase 4): every machine carries the best measured
    # scan any lab runs on it (per-roll scans; 120 frame sizes tried).
    # Hand-checked expectation for the fixture, in the plan 6.5 "biggest"
    # ordering (largest print, then detail, then MP): the Large 120 scan
    # fills 11x14 at 300 DPI. Its "any frame size" reading keeps the
    # 645/6x6 variant's short side on the 645 aspect: 4000 x 5397 =
    # 21.6 MP, estimated, which reaches "Beyond 35mm" and ranks above
    # the exact 6x7 reading ("Less detail than a 35mm scan", 20 MP).
    data = build_site_json(FIXTURES)
    entries = cast(list[dict[str, object]], data["equipment"])
    by_id = {e["id"]: e for e in entries}
    best = cast(dict[str, object] | None, by_id["example-minilab-scanner"]["best_scan"])
    assert best == {
        "print_size": [11, 14],
        "detail": "Beyond 35mm",
        "mp": 21.59036144578313,
        "confidence": "estimated",
    }
    # A processor with no roll scans referencing it has no best scan.
    assert by_id["example-dip-dunk"]["best_scan"] is None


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


def test_lab_equipment_ids_resolve_type_to_single_machine() -> None:
    # A specialty scan with no named machine attributes to the type's single
    # machine — labs rarely publish a drum scanner's make and model. Named
    # machines and processing equipment pass through unchanged.
    data = build_site_json(FIXTURES)
    entries = cast(list[dict[str, object]], data["equipment"])
    by_id = {e["id"]: e for e in entries}
    # The lab names the minilab scanner and the dip & dunk line; its drum
    # scan names no machine, so it attributes to the single drum machine.
    assert by_id["example-minilab-scanner"]["used_by"] == ["valid-lab"]
    assert by_id["example-dip-dunk"]["used_by"] == ["valid-lab"]
    assert by_id["example-drum-scanner"]["used_by"] == ["valid-lab"]
