"""Command line interface: `filmlabs validate`."""

import argparse
import sys
from pathlib import Path

from .validate import validate_all


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", type=Path, default=Path("data"))
    parser = argparse.ArgumentParser(prog="filmlabs", parents=[common])
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("validate", help="validate data/ against the schema", parents=[common])
    args = parser.parse_args(argv)

    if args.command == "validate":
        report = validate_all(args.data_dir)
        for warning in report.warnings:
            print(f"warning: {warning}", file=sys.stderr)
        for error in report.errors:
            print(f"error: {error}", file=sys.stderr)
        if report.ok:
            print("validation passed")
        return 0 if report.ok else 1
    return 2  # argparse makes this unreachable
