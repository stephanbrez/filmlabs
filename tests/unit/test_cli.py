"""CLI tests: exit codes for the validate command."""

from pathlib import Path

import yaml

from filmlabs.cli import main

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def test_validate_passes_on_valid_fixture() -> None:
    assert main(["validate", "--data-dir", str(FIXTURES)]) == 0


def test_validate_fails_on_broken_data(tmp_path: Path) -> None:
    broken = tmp_path / "data"
    broken.mkdir()
    (broken / "city.yaml").write_text(
        (FIXTURES / "city.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (broken / "labs").mkdir()
    (broken / "labs" / "broken.yaml").write_text(
        yaml.safe_dump({"name": "Broken", "locations": []}, sort_keys=False), encoding="utf-8"
    )
    assert main(["validate", "--data-dir", str(broken)]) == 1
