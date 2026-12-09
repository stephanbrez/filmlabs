"""Command line interface: `filmlabs validate`, `filmlabs export`."""

import argparse
import sys
from pathlib import Path

from .audit import audit_all
from .export import export_quotes, export_schema, export_site
from .validate import validate_all


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", type=Path, default=Path("data"))
    parser = argparse.ArgumentParser(prog="filmlabs", parents=[common])
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("validate", help="validate data/ against the schema", parents=[common])
    export = subparsers.add_parser(
        "export", help="export validated data as the site JSON", parents=[common]
    )
    export.add_argument("--out", type=Path, default=Path("site/src/data/site.json"))
    quotes = subparsers.add_parser(
        "quotes",
        help="write the Python reference's quote totals for every lab and job",
        parents=[common],
    )
    quotes.add_argument("--out", type=Path, default=Path("site/src/data/quotes.json"))
    schema = subparsers.add_parser(
        "schema", help="write the lab file JSON Schema", parents=[common]
    )
    schema.add_argument("--out", type=Path, default=Path("docs/schema.json"))
    subparsers.add_parser(
        "audit", help="audit scan sizes and depth (plan 2c step 2)", parents=[common]
    )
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
    if args.command == "export":
        export_site(args.data_dir, args.out)
        print(f"wrote {args.out}")
        return 0
    if args.command == "quotes":
        export_quotes(args.data_dir, args.out)
        print(f"wrote {args.out}")
        return 0
    if args.command == "schema":
        export_schema(args.out)
        print(f"wrote {args.out}")
        return 0
    if args.command == "audit":
        print(audit_all(args.data_dir))
        return 0
    return 2  # argparse makes this unreachable
