"""Fill in missing location coordinates via Nominatim (plan Phase 1).

Geocoding happens once per location; results are stored in the lab file
(plan section 1: "Map coordinates: looked up once per location and
stored in the lab file"). Run after scripts/migrate_notion.py:

    uv run python scripts/geocode.py

Rewrites lab files with their header comment preserved; rate-limited to
about one request per second per the Nominatim usage policy.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = ROOT / "data/labs"
USER_AGENT = "filmlabs-migration/0.1 (one-off geocoding at import time)"

# One-off query fixes for addresses Notion stored messily (verified
# against the lab's stated borough/zip). Matching addresses are
# re-geocoded even if coordinates already exist.
ADDRESS_FIXES: tuple[tuple[str, str], ...] = (
    (
        "31 Washington Square West, Suite 3R-C, New York, 10011",
        "31 Washington Square West, New York, NY 10011",
    ),
    ("181 N 11th st in Brooklyn, NY", "181 N 11th Street, Brooklyn, NY 11211"),
    (
        "321 Starr Street, Suite E, Brooklyn, NY 11237",
        "321 Starr Street, Brooklyn, NY 11237",
    ),
    ("119 W 23rd Str, New York, NY 10011", "119 West 23rd Street, New York, NY 10011"),
    # '1717 Broadway #310 Brooklyn' geocoded to Midtown Manhattan; the
    # zip says Brooklyn 11207.
    ("1717 Broadway #310 Brooklyn, NY 11207", "1717 Broadway, Brooklyn, NY 11207"),
    # "Unit 2" is not an OSM address part; the zip says Williamsburg.
    ("185 Broadway, Unit 2, Brooklyn, NY 11211", "185 Broadway, Brooklyn, NY 11211"),
)
_FIX_MAP = dict(ADDRESS_FIXES)


def geocode(address: str) -> tuple[float, float] | None:
    address = _FIX_MAP.get(address, address)
    query = urllib.parse.urlencode({"q": address, "format": "json", "limit": 1})
    request = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/search?{query}",
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        results = json.load(response)
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])


def split_header(text: str) -> tuple[str, str]:
    """Header comment lines up to the first mapping key."""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("#") or not line.strip():
            continue
        return "".join(lines[:i]), "".join(lines[i:])
    return "", text


def main() -> int:
    failures: list[str] = []
    for path in sorted(LABS_DIR.glob("*.yaml")):
        header, body = split_header(path.read_text(encoding="utf-8"))
        data = yaml.safe_load(body)
        changed = False
        for location in data.get("locations", []):
            has_coords = location.get("lat") is not None
            if has_coords and location["address"] not in ADDRESS_FIXES:
                continue
            address = location["address"]
            result = geocode(address)
            time.sleep(1.1)
            if result is None:
                failures.append(f"{path.name}: {address}")
                continue
            lat, lng = result
            # Keep key order readable: address, area, lat, lng, rest.
            area = location["area"]
            rest = {k: v for k, v in location.items() if k not in ("address", "area")}
            location.clear()
            location.update({"address": address, "area": area, "lat": lat, "lng": lng, **rest})
            changed = True
            print(f"{path.name}: {address} -> ({lat:.5f}, {lng:.5f})")
        if changed:
            path.write_text(
                header + yaml.dump(data, sort_keys=False, allow_unicode=True, width=100),
                encoding="utf-8",
            )
    if failures:
        print("not found:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1
    print("all locations geocoded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
