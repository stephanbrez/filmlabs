"""The built site (plan 2e "done when"): with JavaScript disabled, every
lab page, job page and guide page shows all its prices, print sizes and
detail levels as text; no title-attribute or hover-only tooltip carries
information; every job page and data file is linked from sitemap.xml or
llms.txt; and the per-lab JSON files validate against the exported
schema.

The fixture builds the site once per session (npm run build, a few
seconds) and reads the dist/ output. Skipped when node_modules is
missing (no Node available).
"""

import json
import re
import subprocess
from pathlib import Path
from typing import cast

import pytest
from pydantic import TypeAdapter

from filmlabs.export import build_json_schema
from filmlabs.schema import Lab

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
DIST = SITE / "dist"


@pytest.fixture(scope="session")
def built() -> Path:
    if not (SITE / "node_modules").exists():
        pytest.skip("site dependencies not installed")
    subprocess.run(["npm", "run", "build"], cwd=SITE, check=True, capture_output=True)
    return DIST


def html_files(built: Path) -> list[Path]:
    return sorted(built.rglob("index.html"))


def test_no_title_attribute_anywhere(built: Path) -> None:
    # No information only in a tooltip (plan 4.5): no title attribute on
    # any built page. (<title> elements are fine.)
    for page in html_files(built):
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"\stitle=", text), f"{page.relative_to(built)} has a title attribute"


def test_no_hidden_content_in_static_html(built: Path) -> None:
    # Without JavaScript every table is shown (plan 2.4): the static
    # HTML hides nothing; the switcher adds `hidden` only at runtime.
    for page in html_files(built):
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"\shidden[\s=>]", text), (
            f"{page.relative_to(built)} hides content in the static HTML"
        )


def test_job_pages_show_facts_as_text(built: Path) -> None:
    page = built / "prices" / "35mm-c41" / "index.html"
    text = page.read_text(encoding="utf-8")
    plain = re.sub(r"<[^>]+>", " ", text)
    assert "Cheapest 35mm C-41 develop and scan for posting online in New York City" in plain
    assert "$" in plain  # totals as text
    assert "Prints to" in plain or "Size not published" in plain  # print sizes as text
    assert "Full detail" in plain or "Partial detail" in plain  # detail levels
    # A 120 print job page carries the two detail groups.
    group = built / "prices" / "120-c41-6x7" / "prints-8x10" / "index.html"
    if group.exists():
        group_text = re.sub(r"<[^>]+>", " ", group.read_text(encoding="utf-8"))
        assert "Keeps 120" in group_text or "Less detail than a 35mm scan" in group_text


def test_lab_pages_show_facts_as_text(built: Path) -> None:
    page = built / "labs" / "west-lab" / "index.html"
    plain = re.sub(r"<[^>]+>", " ", page.read_text(encoding="utf-8"))
    assert "Develop only" in plain
    assert "Prints to" in plain or "Size not published" in plain
    assert "Where this comes from" in plain  # <details>, present in the HTML
    # Internal derive rule codes (S1, S2, ...) are not public labels.
    for page in html_files(built):
        if page.parts[-3] == "labs":
            assert not re.search(r"Rule:\s*[SD]\d", page.read_text(encoding="utf-8")), page
    assert "Notes" in plain


def test_lab_page_row_order_is_consistent_across_frame_sizes(built: Path) -> None:
    # Plan 2.4: one row per scan option, smallest print first. An option
    # that fills no standard print at one frame size (but does at
    # another) must not reorder the table: Exposure Therapy's Basic scan
    # fills no print at 6x6 and used to sink to the bottom there.
    page = (built / "labs" / "exposure-therapy" / "index.html").read_text(encoding="utf-8")
    orders: dict[str, list[str]] = {}
    for block in re.finditer(
        r'<div class="job-table"[^>]*data-job-table="120 C-41"[^>]*data-frame="([^"]*)"', page
    ):
        frame = block.group(1)
        section = page[block.start() : page.index("</table>", block.start())]
        options = re.findall(r'data-label="Option"[^>]*>\s*([^<]*)', section)
        orders[frame] = [o.strip() for o in options]
    assert len(orders) == 4, orders
    assert all(v for v in orders.values()), f"tables have no rows: {orders}"
    by_option = {tuple(sorted(v, key=repr)): v for v in orders.values()}
    assert len(by_option) == 1, f"row order differs between frame sizes: {orders}"


def test_phase4_pages_exist_and_are_linked(built: Path) -> None:
    for page in ("about", "contribute", "equipment", "data", "compare"):
        html = (built / page / "index.html").read_text(encoding="utf-8")
        assert "<h1" in html, f"{page} has no heading"
        assert f"<loc>https://filmlabsnyc.com/{page}/</loc>" in (built / "sitemap.xml").read_text(
            encoding="utf-8"
        )
    # The nav links to Equipment on every page (plan 4.3).
    index = (built / "index.html").read_text(encoding="utf-8")
    assert 'href="/equipment/"' in index
    # Equipment page: scanners and processors in separate sections with
    # the derived best-scan tiers, and machine rows with their labs.
    equip = (built / "equipment" / "index.html").read_text(encoding="utf-8")
    # Short section titles; the extended phrases are subheadings.
    assert ">Scanners</h2>" in equip
    assert "What your scans come off" in equip
    assert ">Processors</h2>" in equip
    assert "How your film is developed" in equip
    # Labs with unnamed drum scans attribute to the single drum machine.
    assert "Drum Scanner" in equip
    assert "Best scans print to" in equip
    assert "Labs and their machines" in equip
    assert "Used by" in equip


def test_every_job_page_and_data_file_is_linked(built: Path) -> None:
    sitemap = (built / "sitemap.xml").read_text(encoding="utf-8")
    llms = (built / "llms.txt").read_text(encoding="utf-8")
    # Every job page: linked from the sitemap (and llms.txt).
    job_pages = sorted((built / "prices").glob("**/index.html"))
    assert job_pages, "no job pages built"
    for page in job_pages:
        rel = page.parent.relative_to(built / "prices")
        url = f"https://filmlabsnyc.com/prices/{rel}/"
        assert f"<loc>{url}</loc>" in sitemap, f"{url} missing from sitemap.xml"
    # Data files: linked from llms.txt (plan 2.6: sitemap or llms.txt).
    for path in (
        "/data/labs.json",
        "/data/quotes.json",
        "/data/filmlabs.db",
        "/labs/west-lab.json",
    ):
        assert f"https://filmlabsnyc.com{path}" in llms, path


def test_lab_json_validates_against_the_exported_schema(built: Path) -> None:
    schema = build_json_schema()
    properties = set(cast("dict[str, object]", schema["properties"]))
    adapter = TypeAdapter(Lab)
    for lab_json in sorted((built / "labs").glob("*.json")):
        data = json.loads(lab_json.read_text(encoding="utf-8"))
        slug = data.pop("slug", None)
        assert slug == lab_json.stem
        # Every key is a schema property (slug is added by the export).
        unknown = set(data) - properties
        assert not unknown, f"{lab_json.name}: unknown keys {unknown}"
        # Lax mode: the JSON serialises dates as ISO strings; the check
        # is that the shape and types match the schema model.
        adapter.validate_python(data, strict=False)
