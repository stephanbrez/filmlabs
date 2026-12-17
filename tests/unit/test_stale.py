"""Stale-price check tests (plan 8.3)."""

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from filmlabs.stale import Fetch, run, to_markdown

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"
NOW = date(2026, 12, 16)
URL = "https://validlab.example.com/prices"

# A lab with two website-sourced URLs (prices_as_of and a developing
# price) and one with an old price and no website sources.
TWO_URLS_LAB = """\
name: Two Urls
locations:
  - address: 1 Test St
    area: north
prices_as_of:
  date: 2026-12-01
  source: { type: website, url: https://a.example.com/prices }
developing:
  - format: 35mm
    process: c41
    turnaround: 3d
    price:
      - amount: 8
        date: 2026-12-01
        source: { type: website, url: https://b.example.com/menu }
"""
OLD_LAB = """\
name: Old Lab
locations:
  - address: 1 Test St
    area: north
developing:
  - format: 35mm
    process: c41
    turnaround: 3d
    price:
      - amount: 8
        date: 2025-01-01
        source: { type: snapshot, ref: notion-labs-2024 }
"""


def fake_fetch(
    content: bytes = b"page",
    final_url: str = URL,
    status: int = 200,
    error: Exception | None = None,
) -> Fetch:
    def fetch(url: str) -> tuple[int, str, bytes]:
        if error is not None:
            raise error
        return status, final_url, content

    return fetch


def tmp_data(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "labs").mkdir(parents=True)
    for name in ("city.yaml", "equipment.yaml"):
        shutil.copy(FIXTURES / name, data / name)
    return data


def test_first_run_stores_hash_and_reports_nothing(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    report = run(FIXTURES, state, fetch=fake_fetch(b"page"), now=NOW, write=True)
    assert report["changed"] == report["unreachable"] == report["moved"] == []
    stored = json.loads(state.read_text(encoding="utf-8"))
    assert stored[URL]["sha256"] == hashlib.sha256(b"page").hexdigest()
    assert stored[URL]["last_checked"] == NOW.isoformat()
    assert to_markdown(report) == ""


def test_changed_content_is_reported(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    run(FIXTURES, state, fetch=fake_fetch(b"old"), now=NOW, write=True)
    report = run(FIXTURES, state, fetch=fake_fetch(b"new"), now=date(2027, 1, 20), write=True)
    assert [entry["url"] for entry in report["changed"]] == [URL]
    entry = report["changed"][0]
    assert entry["labs"] == [{"slug": "valid-lab", "name": "Valid Lab"}]
    assert entry["last_checked"] == NOW.isoformat()


def test_unchanged_content_is_not_reported(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    run(FIXTURES, state, fetch=fake_fetch(b"same"), now=NOW, write=True)
    report = run(FIXTURES, state, fetch=fake_fetch(b"same"), now=date(2027, 1, 20))
    assert report["changed"] == report["moved"] == report["unreachable"] == []


def test_redirect_to_another_domain_is_moved(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    run(FIXTURES, state, fetch=fake_fetch(b"page"), now=NOW, write=True)
    report = run(
        FIXTURES,
        state,
        fetch=fake_fetch(b"page", final_url="https://validlab.example.org/prices"),
        now=date(2027, 1, 20),
    )
    assert [entry["url"] for entry in report["moved"]] == [URL]
    assert report["changed"] == []


def test_fetch_exception_is_unreachable(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    run(FIXTURES, state, fetch=fake_fetch(), now=NOW, write=True)
    report = run(
        FIXTURES,
        state,
        fetch=fake_fetch(error=TimeoutError(URL)),
        now=date(2027, 1, 20),
    )
    assert [entry["url"] for entry in report["unreachable"]] == [URL]
    assert report["unreachable"][0]["last_checked"] == NOW.isoformat()


def test_non_200_is_unreachable(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    report = run(FIXTURES, state, fetch=fake_fetch(b"blocked", status=403), now=NOW, write=True)
    assert [entry["url"] for entry in report["unreachable"]] == [URL]
    assert report["changed"] == []


def test_urls_are_deduplicated_and_state_is_sorted(tmp_path: Path) -> None:
    data = tmp_data(tmp_path)
    (data / "labs" / "two-urls.yaml").write_text(TWO_URLS_LAB, encoding="utf-8")
    state = tmp_path / "state.json"
    report = run(data, state, fetch=fake_fetch(b"page"), now=NOW, write=True)
    assert report["changed"] == []
    stored = json.loads(state.read_text(encoding="utf-8"))
    assert list(stored) == [
        "https://a.example.com/prices",
        "https://b.example.com/menu",
    ]


def test_state_file_round_trips_deterministically(tmp_path: Path) -> None:
    data = tmp_data(tmp_path)
    (data / "labs" / "two-urls.yaml").write_text(TWO_URLS_LAB, encoding="utf-8")
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    run(data, first, fetch=fake_fetch(b"page"), now=NOW, write=True)
    run(data, second, fetch=fake_fetch(b"page"), now=NOW, write=True)
    assert first.read_bytes() == second.read_bytes()


def test_stale_labs_are_reported_separately(tmp_path: Path) -> None:
    data = tmp_data(tmp_path)
    (data / "labs" / "old-lab.yaml").write_text(OLD_LAB, encoding="utf-8")
    report = run(data, tmp_path / "state.json", fetch=fake_fetch(), now=NOW)
    assert [entry["slug"] for entry in report["stale"]] == ["old-lab"]
    assert report["stale"][0]["last_verified"] == "2025-01-01"


def test_lab_exactly_12_months_old_is_not_stale(tmp_path: Path) -> None:
    data = tmp_data(tmp_path)
    (data / "labs" / "old-lab.yaml").write_text(
        OLD_LAB.replace("date: 2025-01-01", "date: 2025-12-16"), encoding="utf-8"
    )
    report = run(data, tmp_path / "state.json", fetch=fake_fetch(), now=NOW)
    assert report["stale"] == []


def test_to_markdown_has_a_section_per_outcome() -> None:
    report: dict[str, Any] = {
        "changed": [
            {
                "url": "https://a.example.com",
                "labs": [{"slug": "a-lab", "name": "A Lab"}],
                "last_checked": "2026-11-03",
            }
        ],
        "unreachable": [{"url": "https://b.example.com", "labs": [], "last_checked": None}],
        "moved": [
            {
                "url": "https://c.example.com",
                "labs": [{"slug": "c-lab", "name": "C Lab"}],
                "last_checked": "2026-11-03",
            }
        ],
        "stale": [{"slug": "old-lab", "name": "Old Lab", "last_verified": "2025-01-01"}],
    }
    text = to_markdown(report)
    for section in ("Changed", "Unreachable", "Moved", "Prices more than 12 months old"):
        assert f"## {section}" in text
    for url in ("https://a.example.com", "https://b.example.com", "https://c.example.com"):
        assert url in text
    assert "A Lab (`a-lab`)" in text
    assert "last checked 2026-11-03" in text
    assert "last verified 2025-01-01" in text
