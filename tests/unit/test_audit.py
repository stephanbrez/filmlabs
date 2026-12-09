"""Tests for the scan-size audit (plan 2c step 2)."""

from pathlib import Path

from filmlabs.audit import audit_all
from filmlabs.cli import main

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"


def test_audit_reports_class_rule_depth_and_coverage() -> None:
    text = audit_all(FIXTURES)
    assert "labs/valid-lab.yaml — Valid Lab" in text
    # Standard: 3000x2000 px on 35mm -> 6 MP, exact, S1, class M.
    assert "35mm: 6.0 MP · M · S1 · 8-bit JPEG" in text
    # Coverage line per lab: both option x format pairs classed.
    assert "coverage: 2/2 classed (exact 2" in text
    assert "Total: 2/2 option x format pairs classed" in text


def test_audit_cli_returns_zero() -> None:
    assert main(["audit", "--data-dir", str(FIXTURES)]) == 0
