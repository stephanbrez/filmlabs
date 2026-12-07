"""Schema and cross-file validation of data/ (plan section 7).

Phase 0 placeholder: runs the empty check so CI wiring works end to end.
The real schema and cross-file checks arrive with the Phase 1 schema.
"""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_all(data_dir: Path) -> Report:
    """Validate every lab file under data_dir/labs; return a report."""
    report = Report()
    labs_dir = data_dir / "labs"
    if not labs_dir.is_dir():
        report.warnings.append(f"no lab directory at {labs_dir}; nothing to validate")
        return report
    lab_files = sorted(labs_dir.glob("*.yaml"))
    if not lab_files:
        report.warnings.append(f"no lab files in {labs_dir}")
    # Phase 1: parse each file against schema.py and run cross-file checks.
    return report
