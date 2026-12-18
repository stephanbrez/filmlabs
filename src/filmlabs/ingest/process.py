# Submission processing pipeline (plan 8.2):
# collect -> draft (AI, plan 8.2 step 2) -> validate + flag (step 3)
# -> pull request (step 4). The Python version runs locally and in the
# `ingest` workflow; tests drive every network step through fakes.

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

import yaml
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

from ..schema import City, Lab, expand_lab, slugify
from ..validate import Report, _load_city, _load_equipment, _load_labs, validate_all
from . import llm as llm_mod
from .draft import Draft, draft_change
from .flags import FetchFn, Flags, GeocodeFn, compute_flags
from .publish import branch_exists, pr_titles, publish_pr
from .submission import Submission, parse_submission

LABS_DIR = "labs"
FOLLOW_UP_LABEL = "needs-follow-up"


def default_fetch(url: str) -> str | None:
    request = urllib.request.Request(url, headers={"User-Agent": "filmlabs-ingest"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body: bytes = response.read()
            return body.decode("utf-8", "replace")
    except Exception:  # any failure is the flag's business
        return None


def default_geocode(address: str) -> tuple[float, float] | None:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": address, "format": "json", "limit": 1}
    )
    request = urllib.request.Request(url, headers={"User-Agent": "filmlabs-ingest"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            results = json.load(response)
    except Exception:
        return None
    if isinstance(results, list) and results:
        first = results[0]
        try:
            return (float(first["lat"]), float(first["lon"]))
        except (KeyError, TypeError, ValueError):
            return None
    return None


def _env_llm(system: str, user: str, images: list[str]) -> str:
    base_url, model, vision_model, api_key = llm_mod.config_from_env()
    # A photo goes to the vision model; without its Tally URL there is
    # nothing to see, so the text model keeps that submission.
    chosen = vision_model if images else model
    return llm_mod.complete(base_url, chosen, api_key, system, user, images)


@dataclass
class Options:
    data_dir: Path
    dry_run: bool = False
    fetch: FetchFn = default_fetch
    geocode: GeocodeFn = default_geocode
    llm: Callable[[str, str, list[str]], str] = _env_llm
    publish: Callable[..., str | None] = publish_pr
    branch_exists: Callable[[str], bool] = lambda branch: branch_exists(branch, Path.cwd())
    pr_titles: Callable[[], list[str]] = lambda: pr_titles(Path.cwd())


@dataclass
class Outcome:
    sub_id: str
    status: str  # "opened", "skipped", "error"
    detail: str = ""
    pr_url: str | None = None
    flags: list[str] = field(default_factory=list)


def _lab_path(data_dir: Path, slug: str) -> Path:
    return data_dir / LABS_DIR / f"{slug}.yaml"


def _dump_lab(lab: Lab) -> str:
    data = lab.model_dump(exclude_none=True, exclude_defaults=True)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


_RUAMEL = YAML()
_RUAMEL.preserve_quotes = True
# Don't wrap long values (addresses, notes) when re-dumping.
_RUAMEL.width = 4096


def _load_commented(path: Path) -> dict[str, object] | None:
    """The lab file as a ruamel CommentedMap, comments attached.

    Unparsable or non-mapping files return None: the merge is skipped,
    as it is today for non-dict files.
    """
    try:
        data = _RUAMEL.load(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _dump_commented(data: dict[str, object]) -> str:
    stream = StringIO()
    _RUAMEL.dump(data, stream)
    return stream.getvalue()


def _validate_draft(data_dir: Path, slug: str) -> tuple[list[str], list[str]]:
    """Section 7 checks on the tree with the drafted file (plan 8.2 step 3)."""
    report = validate_all(data_dir)
    errors = [m for ctx, m in _messages(report.errors) if ctx.startswith(f"{LABS_DIR}/{slug}.yaml")]
    warnings = [
        m for ctx, m in _messages(report.warnings) if ctx.startswith(f"{LABS_DIR}/{slug}.yaml")
    ]
    return errors, warnings


def _messages(messages: list[str]) -> list[tuple[str, str]]:
    out = []
    for message in messages:
        ctx, _, rest = message.partition(": ")
        out.append((ctx, rest))
    return out


def _pii_check(texts: list[str], sub: Submission) -> str | None:
    """No personal data reaches the repo (plan 6.3, 8.2.4)."""
    if sub.email and any(sub.email in text for text in texts):
        return "the draft output contains the submitter's email; refusing to publish"
    return None


def _parse_lab(draft: Draft) -> tuple[Lab | None, list[str]]:
    try:
        # Lax here on purpose: the draft arrives as JSON (ISO date strings,
        # maybe ints for money). The written YAML file is validated
        # strictly afterwards, so nothing lax reaches the repo.
        return Lab.model_validate(expand_lab(draft.lab), strict=False), []
    except ValidationError as exc:
        return None, _validation_messages(exc)


def _validation_messages(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]


def _update_target(data_dir: Path, slug_guess: str, labs: list[tuple[str, Lab]]) -> Path | None:
    path = _lab_path(data_dir, slug_guess)
    if path.is_file():
        return path
    # The form's lab picker may send the display name; resolve it.
    return next(
        (
            _lab_path(data_dir, slug)
            for slug, lab in labs
            if slugify(lab.name).lower() == slugify(slug_guess).lower()
        ),
        None,
    )


def _merge_lab(current: dict[str, object], draft: dict[str, object]) -> dict[str, object]:
    """Merge a draft over the current lab mapping.

    Dicts merge recursively; price reading lists combine (deduped, newest
    first); locations, developing and scan options merge by their key
    (address / format+process / label); string lists union. Anything else
    the draft supplies wins.

    `current` may be a ruamel CommentedMap: `.copy()` keeps its comment
    attachments, so comments on untouched fields survive the merge.
    """
    merged: dict[str, object] = current.copy()
    for key, value in draft.items():
        existing = merged.get(key)
        if key == "price" and isinstance(value, list) and isinstance(existing, list):
            merged[key] = _merge_readings(existing, value)
        elif key == "locations" and isinstance(value, list) and isinstance(existing, list):
            known = {
                loc.get("address")
                for loc in existing
                if isinstance(loc, dict) and isinstance(loc.get("address"), str)
            }
            merged[key] = existing + [
                loc for loc in value if not (isinstance(loc, dict) and loc.get("address") in known)
            ]
        elif (
            key in ("developing", "roll_scans", "specialty_scans")
            and isinstance(value, list)
            and isinstance(existing, list)
        ):
            merged[key] = _merge_option_list(key, existing, value)
        elif isinstance(value, dict) and isinstance(existing, dict):
            merged[key] = _merge_lab(existing, value)
        elif (
            isinstance(value, list)
            and isinstance(existing, list)
            and existing
            and all(isinstance(x, str) for x in (*existing, *value))
        ):
            merged[key] = existing + [x for x in value if x not in existing]
        else:
            merged[key] = value
    return merged


def _merge_readings(existing: list[object], draft: list[object]) -> list[object]:
    readings = [*existing, *[r for r in draft if r not in existing]]
    return sorted(
        readings,
        key=lambda r: str(r.get("date", "")) if isinstance(r, dict) else "",
        reverse=True,
    )


def _option_key(kind: str, entry: object) -> object:
    if not isinstance(entry, dict):
        return None
    if kind == "developing":
        return (entry.get("format"), entry.get("process"))
    return entry.get("label")


def _merge_option_list(kind: str, existing: list[object], draft: list[object]) -> list[object]:
    merged = list(existing)
    index = {
        _option_key(kind, entry): i
        for i, entry in enumerate(merged)
        if _option_key(kind, entry) is not None
    }
    for entry in draft:
        if not isinstance(entry, dict):
            merged.append(entry)
            continue
        i = index.get(_option_key(kind, entry))
        if i is None:
            merged.append(entry)
        else:
            merged[i] = _merge_lab(merged[i], entry)  # type: ignore[arg-type]
    return merged


def process_submission(
    payload: dict[str, object], options: Options, known_titles: list[str] | None = None
) -> Outcome:
    try:
        sub = parse_submission(payload)
    except ValueError as exc:
        return Outcome(str(payload.get("id", "?")), "error", str(exc))
    sub_id = sub.id

    data_dir = options.data_dir
    city = _load_city_for(data_dir)
    if city is None:
        return Outcome(sub_id, "error", "no valid city.yaml next to data/")

    repo_root = data_dir.parent
    branch = f"ingest/{sub.id}"
    # A PR title keeps carrying the id after its branch is deleted
    # (squash-merge with auto-delete), so both markers dedupe.
    if not options.dry_run and (
        options.branch_exists(branch) or any(f"[{sub_id}]" in t for t in known_titles or [])
    ):
        return Outcome(sub_id, "skipped", f"submission {sub_id} already ingested")

    labs = _load_labs_for(data_dir)
    target: Path | None = None
    current_yaml: str | None = None
    if sub.kind == "update":
        slug_guess = sub.lab_slug or ""
        target = _update_target(data_dir, slug_guess, labs)
        if not slug_guess or target is None:
            return Outcome(sub_id, "error", f"update target {slug_guess!r} has no lab file")
        current_yaml = target.read_text(encoding="utf-8")
    try:
        draft = draft_change(
            sub,
            current_yaml,
            [lab.name for _, lab in labs],
            sorted(_load_equipment_for(data_dir)),
            options.llm,
        )
    except (
        json.JSONDecodeError,
        ValidationError,
        KeyError,
        TypeError,
        llm_mod.LLMConfigError,
        # Network failures (timeout, DNS, HTTP) are per-submission
        # outcomes, not crashes: the next hourly run retries.
        OSError,
    ) as exc:
        return Outcome(sub_id, "error", f"drafting failed: {exc}")

    if target is None and draft.action == "update":
        # A "new lab" the draft recognised as an existing lab: treat it
        # as an update so nothing in the file is lost (plan 8.2).
        target = _update_target(data_dir, draft.slug, labs)
    if target is not None:
        current = _load_commented(target)
        if current is not None:
            # Mechanical merge: the draft adds or changes fields; data it
            # left out survives (plan 6.6: never delete data unasked).
            # Loading through ruamel keeps the file's comments attached;
            # the update is dumped back through ruamel below.
            draft.lab = _merge_lab(current, draft.lab)

    lab, parse_errors = _parse_lab(draft)
    flags = compute_flags(sub, lab, draft.unclear, labs, city, options.fetch, options.geocode)
    flags.flags.extend(f"draft does not validate: {e}" for e in parse_errors)

    path = _lab_path(data_dir, draft.slug)
    if isinstance(draft.lab, CommentedMap):
        # Update of an existing file: dump the merged commented map so
        # its comments survive. The validated model checked this content.
        yaml_text = _dump_commented(draft.lab)
    elif lab is not None:
        yaml_text = _dump_lab(lab)
    else:
        yaml_text = yaml.safe_dump(draft.lab, sort_keys=False, allow_unicode=True)
    if pii := _pii_check([yaml_text], sub):
        return Outcome(sub_id, "error", pii)

    validation_errors: list[str] = []
    validation_warnings: list[str] = []
    if not options.dry_run:
        path.write_text(yaml_text, encoding="utf-8")
        validation_errors, validation_warnings = _validate_draft(data_dir, draft.slug)
        flags.flags.extend(f"draft does not validate: {e}" for e in validation_errors)
        flags.warnings.extend(validation_warnings)

    body = _pr_body(sub, draft, flags, validation_warnings)
    if pii := _pii_check([body], sub):
        return Outcome(sub_id, "error", pii)

    title = f"Lab submission: {_display_name(sub, labs)} [{sub.id}]"
    if options.dry_run:
        detail = (
            f"dry run: would write {path.name} on branch {branch}; "
            f"flags: {'; '.join(flags.flags) if flags.flags else 'none'}"
        )
        return Outcome(sub_id, "skipped", detail)

    labels = [FOLLOW_UP_LABEL] if flags.needs_follow_up else []
    url = options.publish(repo_root, [path], branch, title, body, labels)
    detail = f"{len(flags.flags)} flags" if flags.flags else "no flags"
    return Outcome(sub_id, "opened", detail, url, flags.flags)


def process_submissions(payloads: list[dict[str, object]], options: Options) -> list[Outcome]:
    # One gh call per run, not per submission.
    titles = options.pr_titles() if payloads and not options.dry_run else []
    return [process_submission(payload, options, titles) for payload in payloads]


def _load_city_for(data_dir: Path) -> City | None:
    return _load_city(data_dir, Report())


def _load_labs_for(data_dir: Path) -> list[tuple[str, Lab]]:
    report = Report()
    city = _load_city(data_dir, report)
    equipment = _load_equipment(data_dir, report)
    if city is None:
        return []
    return _load_labs(data_dir / LABS_DIR, city, equipment, report)


def _load_equipment_for(data_dir: Path) -> set[str]:
    return set(_load_equipment(data_dir, Report()))


def _display_name(sub: Submission, labs: list[tuple[str, Lab]]) -> str:
    """The lab's name as written in the repo, not the form's slug."""
    if sub.kind == "update" and sub.lab_slug:
        for _, existing in labs:
            if slugify(existing.name) == sub.lab_slug:
                return existing.name
    return sub.display_name


def _pr_body(sub: Submission, draft: Draft, flags: Flags, warnings: list[str]) -> str:
    lines = [
        f"Submission `{sub.id}` from the Tally form, seen {sub.date_seen.isoformat()}.",
        f"Kind: {sub.kind} · source: {sub.source}",
    ]
    if sub.source_url:
        lines.append(f"Source URL: {sub.source_url}")
    if sub.upload_name:
        lines.append("A price list or receipt photo was uploaded; it stays in Tally (plan 6.3).")
    lines += ["", "## Draft notes", "", draft.notes or "_(none)_"]
    if flags.flags:
        lines += ["", "## Flags (needs-follow-up)", "", *[f"- {f}" for f in flags.flags]]
    if warnings:
        lines += ["", "## Validation warnings", "", *[f"- {w}" for w in warnings]]
    lines += [
        "",
        "Review, edit or close; merging deploys the site. Contact the "
        "submitter through Tally when flagged (no email is stored here).",
    ]
    return "\n".join(lines) + "\n"
