"""Stale-price check (plan 8.3).

A monthly GitHub Action re-fetches every website-sourced URL in the lab
files and opens an issue listing what moved. Three outcomes, reported
separately because they mean different things:

- ``changed``: the page loads and differs from last time; check prices.
- ``unreachable``: blocked (403), certificate error, timeout. Common for
  Yelp and Instagram; a certificate error on the lab's own site may mean
  it closed. Check by hand.
- ``moved``: the page redirects to another domain; the lab may have
  rebranded or merged.

The state (the sha256 of each page at the last check) lives in
``data/stale-check.json``, committed back by the workflow so the next
run compares against it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from .derive import last_verified
from .schema import Lab
from .validate import Report, _load_city, _load_equipment, _load_labs

USER_AGENT = "filmlabs.nyc stale-price-check (+https://filmlabsnyc.com)"
TIMEOUT_SECONDS = 20


class Fetch(Protocol):
    def __call__(self, url: str) -> tuple[int, str, bytes]: ...


class StaleReport(dict[str, Any]):
    """The report: ``changed``, ``unreachable``, ``moved`` and ``stale`` lists."""

    def to_markdown(self) -> str:
        return to_markdown(self)


def fetch_url(url: str) -> tuple[int, str, bytes]:
    """Fetch a page with a browser-ish User-Agent, following redirects.

    Raises on any non-200 status (urllib raises ``HTTPError``), on
    timeouts and on connection or certificate errors.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.status, response.geturl(), response.read()


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def _website_urls(lab: Lab) -> Iterator[str]:
    """Every website-sourced URL anywhere in a lab file (plan 8.3)."""

    def walk(node: object) -> Iterator[str]:
        if isinstance(node, Mapping):
            if node.get("type") == "website" and node.get("url"):
                yield str(node["url"])
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for item in node:
                yield from walk(item)

    yield from walk(lab.model_dump(mode="python"))


def _labs(data_dir: Path) -> list[tuple[str, Lab]]:
    report = Report()
    city = _load_city(data_dir, report)
    if city is None:
        return []
    equipment = _load_equipment(data_dir, report)
    labs = _load_labs(data_dir / "labs", city, equipment, report)
    for message in report.warnings:
        print(f"warning: {message}", file=sys.stderr)
    for message in report.errors:
        print(f"error: {message}", file=sys.stderr)
    return labs


def _one_year_before(day: dt.date) -> dt.date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def _entry(
    url: str, labs: Sequence[tuple[str, str]], stored: Mapping[str, Any] | None
) -> dict[str, Any]:
    return {
        "url": url,
        "labs": [{"slug": slug, "name": name} for slug, name in labs],
        "last_checked": stored.get("last_checked") if stored else None,
    }


def _load_state(state_path: Path) -> dict[str, dict[str, str]]:
    if not state_path.is_file():
        return {}
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    return {str(url): entry for url, entry in raw.items()}


def run(
    data_dir: Path,
    state_path: Path,
    *,
    fetch: Fetch | None = None,
    now: dt.date | None = None,
    write: bool = False,
) -> StaleReport:
    """Check every website-sourced URL and every lab's price age (plan 8.3).

    ``write=True`` refreshes the state file with the hash and date of
    every page that could be fetched; unreachable pages get no entry, so
    the next run treats them as first sight again once they respond.
    """
    do_fetch = fetch if fetch is not None else fetch_url
    today = now if now is not None else dt.date.today()
    state = _load_state(state_path)
    labs = _labs(data_dir)

    targets: dict[str, list[tuple[str, str]]] = {}
    for slug, lab in labs:
        for url in dict.fromkeys(_website_urls(lab)):  # one URL, many readings
            targets.setdefault(url, []).append((slug, lab.name))

    checked: dict[str, dict[str, str]] = {}
    changed: list[dict[str, Any]] = []
    unreachable: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    for url in sorted(targets):
        stored = state.get(url)
        try:
            status, final_url, content = do_fetch(url)
        except Exception:
            unreachable.append(_entry(url, targets[url], stored))
            continue
        digest = hashlib.sha256(content).hexdigest()
        checked[url] = {"sha256": digest, "last_checked": today.isoformat()}
        if status != 200:
            unreachable.append(_entry(url, targets[url], stored))
        elif _host(final_url) != _host(url):
            moved.append(_entry(url, targets[url], stored))
        elif stored is None or stored.get("sha256") == digest:
            pass  # ok: first sight (never reported as changed) or unchanged
        else:
            changed.append(_entry(url, targets[url], stored))

    stale = [
        {
            "slug": slug,
            "name": lab.name,
            "last_verified": verified.isoformat(),
        }
        for slug, lab in labs
        if (verified := last_verified(lab)) is not None and verified < _one_year_before(today)
    ]

    if write:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(checked, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return StaleReport(changed=changed, unreachable=unreachable, moved=moved, stale=stale)


_SECTIONS = (
    ("changed", "Changed — page differs from last time, check the prices"),
    ("unreachable", "Unreachable — blocked, timed out or certificate error; check by hand"),
    ("moved", "Moved — redirects to another domain; the lab may have rebranded or merged"),
)


def to_markdown(report: Mapping[str, Any]) -> str:
    """GitHub issue body for a report; empty when there is nothing to report."""
    sections: list[str] = []
    for key, title in _SECTIONS:
        entries = report.get(key) or []
        if not entries:
            continue
        lines = [f"## {title}", ""]
        for entry in entries:
            names = ", ".join(f"{lab['name']} (`{lab['slug']}`)" for lab in entry["labs"])
            line = f"- {entry['url']} — {names}"
            if entry.get("last_checked"):
                line += f" (last checked {entry['last_checked']})"
            lines.append(line)
        sections.append("\n".join(lines))
    stale = report.get("stale") or []
    if stale:
        lines = ["## Prices more than 12 months old", ""]
        for entry in stale:
            lines.append(
                f"- {entry['name']} (`{entry['slug']}`) — last verified {entry['last_verified']}"
            )
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + ("\n" if sections else "")


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="filmlabs.stale", description="stale-price check (plan 8.3)"
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--state", type=Path, default=Path("data/stale-check.json"))
    parser.add_argument(
        "--write", action="store_true", help="update the state file with fresh hashes"
    )
    parser.add_argument("--report", type=Path, help="write the markdown issue body here")
    args = parser.parse_args(argv)
    text = to_markdown(run(args.data_dir, args.state, write=args.write))
    if not text:
        print("stale check: nothing to report")
        return 0
    if args.report:
        args.report.write_text(text, encoding="utf-8")
        print(f"wrote {args.report}")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
