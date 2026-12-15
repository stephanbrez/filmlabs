# Tally API client (plan 8.2 step 1). stdlib only; the API shape lives
# in this module so a Tally change is a one-file fix. Unverified against
# the live API: written from Tally's documented v1 endpoints
# (GET /submissions?formId=..., cursor pagination).

from __future__ import annotations

import json
import urllib.request

TALLY_API = "https://api.tally.so"


def _get_json(url: str, token: str) -> dict[str, object]:
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)  # type: ignore[no-any-return]


def fetch_submissions(form_id: str, token: str) -> list[dict[str, object]]:
    """All submissions for a form, oldest page first.

    The pipeline decides what is new; Tally's filter params differ per
    plan tier, so we page through everything and let the caller dedupe
    against existing pull requests.
    """
    out: list[dict[str, object]] = []
    after: str | None = None
    while True:
        url = f"{TALLY_API}/submissions?formId={form_id}&page[size]=100"
        if after:
            url += f"&page[after]={after}"
        page = _get_json(url, token)
        items = page.get("submissions", [])
        if isinstance(items, list):
            out.extend(item for item in items if isinstance(item, dict))
        has_more = page.get("hasMore")
        next_cursor = page.get("nextCursor")
        if has_more is True and isinstance(next_cursor, str):
            after = next_cursor
        else:
            break
    return out
