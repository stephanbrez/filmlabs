"""Command line interface: `filmlabs validate`, `filmlabs export`,
`filmlabs ingest`."""

import argparse
import os
import sys
from pathlib import Path

from .audit import audit_all
from .export import export_quotes, export_schema, export_site, export_sqlite
from .ingest import Options, process_submissions
from .ingest.llm import LLMConfigError, config_from_env
from .ingest.tally import fetch_submissions
from .stale import run as run_stale_check
from .validate import Report, _load_city, validate_all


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
    sqlite = subparsers.add_parser(
        "sqlite",
        help="write the SQLite download (Phase 4)",
        parents=[common],
    )
    sqlite.add_argument("--out", type=Path, default=Path("site/public/data/filmlabs.db"))
    stale = subparsers.add_parser(
        "stale-check",
        help="re-check website-sourced prices and report changed pages (plan 8.3)",
        parents=[common],
    )
    stale.add_argument("--state", type=Path, default=Path("data/stale-check.json"))
    stale.add_argument(
        "--write", action="store_true", help="update the state file with fresh hashes"
    )
    stale.add_argument("--report", type=Path, help="write the markdown report here")
    ingest = subparsers.add_parser(
        "ingest",
        help="process new Tally submissions into pull requests (plan 8.2)",
        parents=[common],
    )
    ingest.add_argument(
        "--dry-run",
        action="store_true",
        help="draft and flag, but write nothing and open no pull request",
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
    if args.command == "sqlite":
        export_sqlite(args.data_dir, args.out)
        print(f"wrote {args.out}")
        return 0
    if args.command == "stale-check":
        stale_report = run_stale_check(args.data_dir, args.state, write=args.write)
        text = stale_report.to_markdown()
        if args.report:
            args.report.write_text(text + "\n", encoding="utf-8")
            print(f"wrote {args.report}")
        else:
            print(text)
        return 0
    if args.command == "ingest":
        return _ingest(args)
    return 2  # argparse makes this unreachable


def _form_id(data_dir: Path) -> str | None:
    city = _load_city(data_dir, Report())
    return city.form.tally_id if city is not None and city.form else None


def _ingest(args: argparse.Namespace) -> int:
    try:
        config_from_env()
    except LLMConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payloads: list[dict[str, object]] = []
    tally_key = os.environ.get("TALLY_API_KEY")
    form = _form_id(args.data_dir)
    if tally_key and form:
        payloads = fetch_submissions(form, tally_key)
    elif not args.dry_run:
        print(
            "error: ingest needs TALLY_API_KEY and a Tally form id in city.yaml (form.tally_id)",
            file=sys.stderr,
        )
        return 1
    outcomes = process_submissions(payloads, Options(data_dir=args.data_dir, dry_run=args.dry_run))
    for outcome in outcomes:
        line = f"{outcome.status}: submission {outcome.sub_id}: {outcome.detail}"
        if outcome.pr_url:
            line += f" -> {outcome.pr_url}"
        print(line)
    if not outcomes:
        print("no new submissions")
        return 0
    return 0 if all(o.status != "error" for o in outcomes) else 1
