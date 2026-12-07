from pathlib import Path

from filmlabs.validate import validate_all


def test_missing_data_dir_passes_with_warning(tmp_path: Path) -> None:
    report = validate_all(tmp_path)
    assert report.ok
    assert report.warnings


def test_empty_labs_dir_passes_with_warning(tmp_path: Path) -> None:
    (tmp_path / "labs").mkdir()
    report = validate_all(tmp_path)
    assert report.ok
    assert report.warnings
