# Tally API client (plan 8.2 step 1). stdlib only; the API shape lives
# in this module so a Tally change is a one-file fix. Verified against
# Tally's documented v1 endpoints (GET /forms/{formId}/submissions,
# page/limit pagination) and its openapi.json, 2026-12-15.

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

    The pipeline decides what is new; we page through everything and
    let the caller dedupe against existing pull requests.
    """
    out: list[dict[str, object]] = []
    number = 1
    while True:
        page = _get_json(f"{TALLY_API}/forms/{form_id}/submissions?page={number}&limit=100", token)
        items = page.get("submissions", [])
        if isinstance(items, list):
            out.extend(
                dict(item, questions=page.get("questions", []))
                for item in items
                if isinstance(item, dict)
            )
        if page.get("hasMore") is True:
            number += 1
        else:
            break
    return out
