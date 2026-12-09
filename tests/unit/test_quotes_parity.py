"""Parity between the committed quotes.json and the Python reference.

site/src/data/quotes.json is the Python reference's standard-quote result
for every lab and job (plan 6.5.1). The site's vitest parity test checks
its matchJob against it; this test keeps the committed file from going
stale when the data or the reference changes.
"""

import json
from pathlib import Path

from filmlabs.export import build_quotes_json

ROOT = Path(__file__).resolve().parents[2]
COMMITTED = ROOT / "site" / "src" / "data" / "quotes.json"


def test_committed_quotes_json_is_current() -> None:
    regenerated = build_quotes_json(ROOT / "data")
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))
    assert regenerated == committed
