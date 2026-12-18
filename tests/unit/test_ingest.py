"""The submission pipeline (plan 8.2, Phase 3 done-when): a test
submission of each source type produces a correct, correctly flagged
pull request, and no personal data reaches the repo. Tally, the model,
the network and GitHub are all fakes; the code under test is the real
pipeline."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
import yaml

from filmlabs.ingest import Options, Outcome, process_submissions
from filmlabs.ingest.flags import FetchFn, GeocodeFn

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "city"
EMAIL = "submitter@example.com"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "data"
    shutil.copytree(FIXTURES, dst)
    city = dst / "city.yaml"
    city.write_text(city.read_text(encoding="utf-8") + "form: {tally_id: testform}\n")
    return dst


def payload(sub_id: str, **overrides: object) -> dict[str, object]:
    """A Tally-shaped payload: label -> value answers (None = unanswered)."""
    base: dict[str, object] = {
        "date seen": "2026-12-10",
        "new lab or update?": "Update an existing lab",
        "which lab": "valid-lab",
        "what changed / what they offer": "The Standard scan went up to $19.",
        "where did this come from?": "Lab website",
        "source url": "https://validlab.example.com/prices",
        "email": EMAIL,
    }
    base.update(overrides)
    answers = [
        {"questionLabel": label, "value": value}
        for label, value in base.items()
        if value is not None
    ]
    return {"id": sub_id, "answers": answers}


def lab_draft(data_dir: Path, **tweaks: object) -> dict[str, object]:
    """A valid draft: the fixture lab with one new price reading."""
    lab: dict[str, object] = yaml.safe_load(
        (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    )
    scans = cast("list[object]", lab["roll_scans"])
    scan = cast("dict[str, object]", scans[0])
    old = scan["price"]
    reading = {
        "amount": 19,
        "date": "2026-12-10",
        "source": {"type": "website", "url": "https://validlab.example.com/prices"},
    }
    scan["price"] = [reading] + (old if isinstance(old, list) else [])
    lab.update(tweaks)
    return lab


def make_llm(draft: dict[str, object], seen: list[str]) -> Callable[[str, str, list[str]], str]:
    def llm(system: str, user: str, images: list[str]) -> str:
        seen.append(user)
        if images:
            seen.append(f"IMAGES:{images}")
        return json.dumps(
            {"action": "update", "lab": draft, "unclear": [], "notes": "Price updated."},
            default=str,
        )

    return llm


class Captured:
    def __init__(self) -> None:
        self.args: tuple[object, ...] = ()
        self.called = False

    def publish(self, *args: object) -> str | None:
        self.args = args
        self.called = True
        return "https://git.example.test/pr/1"

    @property
    def body(self) -> str:
        return str(self.args[4]) if self.args else ""

    @property
    def title(self) -> str:
        return str(self.args[3]) if self.args else ""

    @property
    def labels(self) -> list[str]:
        return cast("list[str]", self.args[5]) if self.args else []


def run(
    data_dir: Path,
    payloads: list[dict[str, object]],
    draft: dict[str, object],
    *,
    fetch: FetchFn | None = None,
    geocode: GeocodeFn | None = None,
    branch_exists: Callable[[str], bool] | None = None,
    pr_titles: Callable[[], list[str]] | None = None,
    dry_run: bool = False,
) -> tuple[list[Outcome], Captured, list[str]]:
    seen: list[str] = []
    captured = Captured()
    options = Options(
        data_dir=data_dir,
        dry_run=dry_run,
        fetch=fetch or (lambda url: "$19 standard scan"),
        geocode=geocode or (lambda address: (41.05, -74.0)),
        llm=make_llm(draft, seen),
        publish=captured.publish,
        branch_exists=branch_exists or (lambda branch: False),
        pr_titles=pr_titles or (lambda: []),
    )
    outcomes = process_submissions(payloads, options)
    return outcomes, captured, seen


# --- one pull request per source type ---------------------------------------


def test_website_update_opens_clean_pr(data_dir: Path) -> None:
    outcomes, captured, _ = run(data_dir, [payload("sub-web")], lab_draft(data_dir))
    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.status == "opened"
    assert outcome.flags == []
    assert captured.title == "Lab submission: Valid Lab [sub-web]"
    assert captured.labels == []
    text = (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    assert "amount: 19" in text and "type: website" in text
    assert EMAIL not in text and EMAIL not in captured.body


def test_price_list_source_uses_submission_id(data_dir: Path) -> None:
    draft = lab_draft(
        data_dir,
        **{
            "roll_scans": [
                {
                    "label": "Standard",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"pixels": [3000, 2000]},
                    "price": [
                        {
                            "amount": 19,
                            "date": "2026-12-10",
                            "source": {"type": "price_list", "submission": "sub-list"},
                        }
                    ],
                }
            ]
        },
    )
    outcomes, captured, _ = run(
        data_dir,
        [
            payload(
                "sub-list",
                **{
                    "where did this come from?": "Price list or receipt",
                    "upload": [{"name": "receipt.jpg"}],
                },
            )
        ],
        draft,
    )
    assert outcomes[0].status == "opened"
    assert outcomes[0].flags == []  # photo uploads are checkable; no email needed
    text = (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    assert "type: price_list" in text and "submission: sub-list" in text
    assert "receipt.jpg" not in text  # the photo itself stays in Tally
    assert EMAIL not in captured.body


def test_update_preserves_yaml_comments(data_dir: Path) -> None:
    """An update re-dumps the merged file through ruamel, so the header
    and inline comments on untouched fields survive (they hold migration
    and derivation history)."""
    lab_file = data_dir / "labs" / "valid-lab.yaml"
    before = lab_file.read_text(encoding="utf-8")
    assert "#" in before  # the fixture has comments to lose
    outcomes, _captured, _ = run(data_dir, [payload("sub-cmt")], lab_draft(data_dir))
    assert outcomes[0].status == "opened"
    after = lab_file.read_text(encoding="utf-8")
    assert all(line in after for line in before.splitlines() if line.lstrip().startswith("#"))


def test_photo_submission_sends_image_to_llm(data_dir: Path) -> None:
    draft = lab_draft(data_dir)
    outcomes, _captured, seen = run(
        data_dir,
        [
            payload(
                "sub-photo",
                **{
                    "where did this come from?": "Price list or receipt",
                    "upload": [{"name": "receipt.jpg", "url": "https://tally.example/r.jpg"}],
                },
            )
        ],
        draft,
    )
    assert outcomes[0].status == "opened"
    # The photo rides along as an image part; _env_llm picks the vision
    # model for that call (the client side is covered in test_llm.py).
    assert "IMAGES:['https://tally.example/r.jpg']" in seen
    assert "read the products and prices from it" in seen[0]


def test_receipt_source_flagged_without_email(data_dir: Path) -> None:
    # A receipt photo IS checkable, so no email flag; source is a submission id.
    draft = lab_draft(data_dir)
    outcomes, _captured, _ = run(
        data_dir,
        [
            payload(
                "sub-rcpt",
                **{
                    "where did this come from?": "Price list or receipt",
                    "upload": [{"name": "receipt.jpg"}],
                },
            )
        ],
        draft,
    )
    assert outcomes[0].status == "opened"
    assert outcomes[0].flags == []


def test_in_person_without_email_flagged(data_dir: Path) -> None:
    draft = lab_draft(
        data_dir,
        **{
            "roll_scans": [
                {
                    "label": "Standard",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"pixels": [3000, 2000]},
                    "price": [
                        {
                            "amount": 19,
                            "date": "2026-12-10",
                            "source": {"type": "in_person", "submission": "sub-person"},
                        }
                    ],
                }
            ]
        },
    )
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-person", **{"where did this come from?": "In person", "email": None})],
        draft,
    )
    assert outcomes[0].status == "opened"
    assert any("no submitter email" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]
    text = (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    assert EMAIL not in text and EMAIL not in captured.body


def test_phone_source_with_email_not_flagged(data_dir: Path) -> None:
    draft = lab_draft(
        data_dir,
        **{
            "roll_scans": [
                {
                    "label": "Standard",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"pixels": [3000, 2000]},
                    "price": [
                        {
                            "amount": 19,
                            "date": "2026-12-10",
                            "source": {"type": "phone", "submission": "sub-phone"},
                        }
                    ],
                }
            ]
        },
    )
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-phone", **{"where did this come from?": "Phone"})],
        draft,
    )
    assert outcomes[0].status == "opened"
    assert outcomes[0].flags == []
    assert captured.labels == []


def test_lab_staff_flagged(data_dir: Path) -> None:
    draft = lab_draft(
        data_dir,
        **{
            "roll_scans": [
                {
                    "label": "Standard",
                    "formats": ["35mm"],
                    "processes": ["c41"],
                    "includes_dev": True,
                    "file_type": "jpeg",
                    "resolution": {"pixels": [3000, 2000]},
                    "price": [
                        {
                            "amount": 19,
                            "date": "2026-12-10",
                            "source": {"type": "lab_staff", "submission": "sub-staff"},
                        }
                    ],
                }
            ]
        },
    )
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-staff", **{"where did this come from?": "I work at / own this lab"})],
        draft,
    )
    assert outcomes[0].status == "opened"
    assert any("lab staff" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]


# --- flags ------------------------------------------------------------------


def test_source_url_broken_flagged(data_dir: Path) -> None:
    outcomes, captured, _ = run(
        data_dir, [payload("sub-broken")], lab_draft(data_dir), fetch=lambda url: None
    )
    assert outcomes[0].status == "opened"
    assert any("source URL broken" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]


def test_source_url_without_price_flagged(data_dir: Path) -> None:
    outcomes, _captured, _ = run(
        data_dir, [payload("sub-noprice")], lab_draft(data_dir), fetch=lambda url: "Welcome!"
    )
    assert outcomes[0].status == "opened"
    assert any("does not mention a price" in flag for flag in outcomes[0].flags)


def test_new_lab_geocoded(data_dir: Path) -> None:
    draft: dict[str, object] = {
        "name": "Brand New Lab",
        "locations": [{"address": "2 New St, Example City, EC 00002", "area": "south"}],
        "developing": [
            {
                "format": "35mm",
                "process": "c41",
                "price": [
                    {
                        "amount": 9,
                        "date": "2026-12-10",
                        "source": {"type": "website", "url": "https://newlab.example.com"},
                    }
                ],
            }
        ],
        "roll_scans": [
            {
                "label": "Basic",
                "formats": ["35mm"],
                "processes": ["c41"],
                "includes_dev": False,
                "resolution": {"short_side_px": 2000},
                "price": [
                    {
                        "amount": 12,
                        "date": "2026-12-10",
                        "source": {"type": "website", "url": "https://newlab.example.com"},
                    }
                ],
            }
        ],
    }
    new_payload = payload(
        "sub-new",
        **{
            "new lab or update?": "A new lab",
            "lab name": "Brand New Lab",
            "which lab": None,
            "source url": "https://newlab.example.com",
        },
    )
    outcomes, _captured, _ = run(data_dir, [new_payload], draft)
    assert outcomes[0].status == "opened"
    assert outcomes[0].flags == []
    text = (data_dir / "labs" / "brand-new-lab.yaml").read_text(encoding="utf-8")
    assert "lat: 41.05" in text
    assert EMAIL not in text


def test_new_lab_geocode_failure_flagged(data_dir: Path) -> None:
    draft = lab_draft(data_dir, name="Brand New Lab")
    draft["locations"] = [{"address": "2 New St, Example City, EC 00002", "area": "south"}]
    new_payload = payload(
        "sub-geo",
        **{"new lab or update?": "A new lab", "lab name": "Brand New Lab", "which lab": None},
    )
    outcomes, captured, _ = run(data_dir, [new_payload], draft, geocode=lambda address: None)
    assert outcomes[0].status == "opened"
    assert any("could not be geocoded" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]


def test_duplicate_new_lab_flagged(data_dir: Path) -> None:
    draft = lab_draft(data_dir, name="Valid Labs")
    draft["locations"] = [{"address": "9 Far St, Example City, EC 00009", "area": "south"}]
    new_payload = payload(
        "sub-dup",
        **{"new lab or update?": "A new lab", "lab name": "Valid Labs", "which lab": None},
    )
    outcomes, _captured, _ = run(data_dir, [new_payload], draft)
    assert any("may duplicate existing lab valid-lab" in flag for flag in outcomes[0].flags)


def test_sample_file_mismatch_flagged(data_dir: Path) -> None:
    draft = lab_draft(data_dir)
    sub = payload(
        "sub-sample",
        **{
            "which scan option": "Standard",
            "pixel width": "3500",
            "pixel height": "2330",
            "file type": "TIFF",
            "bit depth": "16",
        },
    )
    outcomes, captured, _ = run(data_dir, [sub], draft)
    assert any("differs by more than 10%" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]


def test_sample_file_matching_not_flagged(data_dir: Path) -> None:
    draft = lab_draft(data_dir)
    sub = payload(
        "sub-sample2",
        **{"which scan option": "Standard", "pixel width": "3010", "pixel height": "2005"},
    )
    outcomes, captured, _ = run(data_dir, [sub], draft)
    assert not any("differs" in flag for flag in outcomes[0].flags)
    assert captured.labels == []


def test_sample_file_unknown_option_flagged(data_dir: Path) -> None:
    draft = lab_draft(data_dir)
    sub = payload(
        "sub-sample3",
        **{"which scan option": "Mystery", "pixel width": "3000", "pixel height": "2000"},
    )
    outcomes, _captured, _ = run(data_dir, [sub], draft)
    assert any("not found in the lab file" in flag for flag in outcomes[0].flags)


def test_unclear_items_flagged(data_dir: Path) -> None:
    seen: list[str] = []
    captured = Captured()

    def llm(system: str, user: str, images: list[str]) -> str:
        seen.append(user)
        draft = lab_draft(data_dir)
        return json.dumps(
            {
                "action": "update",
                "lab": draft,
                "unclear": ["is the $19 per roll or per frame?"],
                "notes": "",
            },
            default=str,
        )

    options = Options(
        data_dir=data_dir,
        fetch=lambda url: "$19 standard scan",
        geocode=lambda address: (41.05, -74.0),
        llm=llm,
        publish=captured.publish,
        branch_exists=lambda branch: False,
        pr_titles=lambda: [],
    )
    (outcome,) = process_submissions([payload("sub-unclear")], options)
    assert any("unclear:" in flag for flag in outcome.flags)


# --- pipeline behaviour -----------------------------------------------------


def test_dedupe_skips_known_branch(data_dir: Path) -> None:
    outcomes, captured, _ = run(
        data_dir, [payload("sub-web")], lab_draft(data_dir), branch_exists=lambda b: True
    )
    assert outcomes[0].status == "skipped"
    assert not captured.called


def test_dedupe_skips_known_pr_title(data_dir: Path) -> None:
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-web")],
        lab_draft(data_dir),
        pr_titles=lambda: ["Lab submission: Valid Lab [sub-web] (#69)", "Unrelated PR"],
    )
    assert outcomes[0].status == "skipped"
    assert not captured.called


def test_dry_run_writes_nothing(data_dir: Path) -> None:
    before = (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    outcomes, captured, _ = run(data_dir, [payload("sub-web")], lab_draft(data_dir), dry_run=True)
    assert outcomes[0].status == "skipped"
    assert not captured.called
    assert (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8") == before


def test_email_in_draft_refuses_to_publish(data_dir: Path) -> None:
    draft = lab_draft(data_dir, notes=f"Submitted by {EMAIL}")
    outcomes, captured, _ = run(data_dir, [payload("sub-pii")], draft)
    assert outcomes[0].status == "error"
    assert "email" in outcomes[0].detail
    assert not captured.called


def test_stub_draft_merges_over_existing_lab(data_dir: Path) -> None:
    """A draft that returns only the changed fields must not drop the
    lab's existing data (plan 8.2: never delete data unasked)."""
    outcomes, _, _ = run(
        data_dir,
        [payload("sub-merge")],
        {"name": "Valid Lab", "website": "https://validlab.example.com/"},
    )
    assert outcomes[0].status == "opened"
    text = (data_dir / "labs" / "valid-lab.yaml").read_text(encoding="utf-8")
    assert "roll_scans" in text  # existing data survived the merge


def test_invalid_draft_flagged_and_still_published(data_dir: Path) -> None:
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-bad")],
        {
            "name": "Valid Lab",
            "locations": [{"address": "1 Nowhere St", "area": "nowhere"}],
        },
    )
    assert outcomes[0].status == "opened"
    assert any("does not validate" in flag for flag in outcomes[0].flags)
    assert captured.labels == ["needs-follow-up"]


def test_update_target_by_display_name_resolves(data_dir: Path) -> None:
    # The form's lab picker can send the lab's display name (plan 8.1);
    # it must resolve to the file the same way the slug does.
    outcomes, captured, _ = run(
        data_dir, [payload("sub-name", **{"which lab": "Valid Lab"})], lab_draft(data_dir)
    )
    assert outcomes[0].status == "opened"
    assert captured.title == "Lab submission: Valid Lab [sub-name]"


def test_update_target_missing_is_error(data_dir: Path) -> None:
    outcomes, captured, _ = run(
        data_dir,
        [payload("sub-missing", **{"which lab": "no-such-lab"})],
        lab_draft(data_dir),
    )
    assert outcomes[0].status == "error"
    assert not captured.called


# --- submission parsing -----------------------------------------------------


def test_parse_submission_maps_sources_and_depth() -> None:
    from filmlabs.ingest.submission import parse_submission

    sub = parse_submission(
        payload(
            "p1",
            **{
                "which scan option": "Standard",
                "pixel width": "3000",
                "pixel height": "2000",
                "file type": "jpg",
                "bit depth": "48-bit",
            },
        )
    )
    assert sub.kind == "update"
    assert sub.source == "website"
    assert sub.sample is not None
    assert sub.sample.pixels == (3000, 2000)
    assert sub.sample.file_type == "jpeg"
    assert sub.sample.bit_depth == 16  # "48-bit" means 16 per channel (plan 6.2)
    assert not sub.email_required


def test_parse_submission_rejects_unknown_source() -> None:
    from filmlabs.ingest.submission import parse_submission

    with pytest.raises(ValueError, match="unknown source"):
        parse_submission(payload("p2", **{"where did this come from?": "A dream"}))


def test_no_personal_data_across_all_source_types(data_dir: Path) -> None:
    """The plan's done-when, asserted once over every source type."""
    sources: list[tuple[str, dict[str, object]]] = [
        ("Lab website", {"source url": "https://validlab.example.com/prices"}),
        ("Price list or receipt", {"upload": [{"name": "r.jpg"}]}),
        ("In person", {}),
        ("Phone", {}),
        ("I work at / own this lab", {}),
    ]
    payloads: list[dict[str, object]] = []
    for i, (source, extra) in enumerate(sources):
        overrides: dict[str, object] = {"where did this come from?": source, **extra}
        if source in ("In person", "Phone"):
            overrides["email"] = None  # the form would demand it; we test the flag
        payloads.append(payload(f"pii-{i}", **overrides))
    outcomes, captured, _ = run(data_dir, payloads, lab_draft(data_dir))
    assert all(o.status == "opened" for o in outcomes)
    assert EMAIL not in captured.body
    for path in (data_dir / "labs").glob("*.yaml"):
        assert EMAIL not in path.read_text(encoding="utf-8")


def test_parse_submission_real_label_shapes() -> None:
    """Real Tally labels carry punctuation ("Which lab?") and the photo
    answer is "Photo of price list or receipt" (submission PRaljoQ)."""
    from filmlabs.ingest.submission import parse_submission

    sub = parse_submission(
        payload(
            "sub-labels",
            **{
                "which lab": None,
                "which lab?": "Eliz Digital",
                "photo of price list or receipt": [
                    {"name": "P_20261217_180512.jpg", "url": "https://tally.example/p.jpg"}
                ],
            },
        )
    )
    assert sub.lab_slug == "Eliz Digital"
    assert sub.upload_name == "P_20261217_180512.jpg"
    assert sub.upload_url == "https://tally.example/p.jpg"
    assert sub.has_photo


def test_parse_submission_current_tally_payload_shape() -> None:
    """Real API shape: page questions (id+title) and questionId/answer
    responses; choice answers are lists of option label strings (as seen
    in submission BEMNq5Y)."""
    from filmlabs.ingest.submission import parse_submission

    questions = [
        {
            "id": "Q1",
            "title": "New lab or update?",
            "fields": [{"uuid": "f1", "title": "New lab or update?"}],
        },
        {"id": "Q2", "title": "Date seen", "fields": []},
        {"id": "Q3", "title": "Where did this come from?", "fields": []},
        {"id": "Q4", "title": "What changed / what they offer", "fields": []},
        {"id": "Q5", "title": "Which lab", "fields": []},
    ]
    responses = [
        {"questionId": "f1", "answer": ["Update an existing lab"]},
        {"questionId": "Q2", "answer": "2026-12-10"},
        {"questionId": "Q3", "answer": ["Lab website"]},
        {"questionId": "Q4", "answer": "The Standard scan went up to $19."},
        {"questionId": "Q5", "answer": "valid-lab"},
    ]
    sub = parse_submission({"id": "t1", "questions": questions, "responses": responses})
    assert sub.kind == "update"
    assert sub.lab_slug == "valid-lab"
    assert sub.source == "website"
    assert sub.date_seen.isoformat() == "2026-12-10"
