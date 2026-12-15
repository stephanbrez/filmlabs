"""CLI tests: exit codes for validate and ingest."""

from pathlib import Path

import pytest
import yaml

from filmlabs.cli import main

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"

_LLM_ENV = {
    "FILMLABS_LLM_BASE_URL": "https://llm.example.test/v1",
    "FILMLABS_LLM_API_KEY": "test-key",
}


def test_validate_passes_on_valid_fixture() -> None:
    assert main(["validate", "--data-dir", str(FIXTURES)]) == 0


def test_ingest_dry_run_without_llm_config_fails(
    tmp_path: Path, monkeypatch: "pytest.MonkeyPatch"
) -> None:
    monkeypatch.delenv("FILMLABS_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("FILMLABS_LLM_API_KEY", raising=False)
    assert main(["ingest", "--dry-run", "--data-dir", str(FIXTURES)]) == 1


def test_ingest_dry_run_with_no_submissions_ok(
    tmp_path: Path, monkeypatch: "pytest.MonkeyPatch"
) -> None:
    for key, value in _LLM_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("TALLY_API_KEY", raising=False)
    assert main(["ingest", "--dry-run", "--data-dir", str(FIXTURES)]) == 0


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
