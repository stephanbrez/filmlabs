# Normalized submission (plan 8.1): what one Tally submission means,
# parsed from the Tally API answer list. The submitter's email lives on
# the Submission so the pipeline can decide "contact through Tally"; it
# never reaches the repo (plan 6.3, 8.2.4).

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, field_validator

SourceKind = Literal["website", "price_list", "receipt", "in_person", "phone", "lab_staff"]

FileType = Literal["jpeg", "tiff", "raw"]


def _coerce_pixels(value: object) -> object:
    if isinstance(value, list):
        return tuple(value)
    return value


class SampleScan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    option_label: str | None = None
    pixels: Annotated[tuple[int, int], BeforeValidator(_coerce_pixels)] | None = None
    file_type: FileType | None = None
    bit_depth: Literal[8, 16] | None = None
    # A file was uploaded; we keep only its read-out details (plan 6.3).
    uploaded: bool = False


class Submission(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str
    date_seen: dt.date
    kind: Literal["new", "update"]
    lab_name: str | None = None  # new lab
    lab_slug: str | None = None  # update: the lab chosen in the form
    changes: str  # free text: what changed / what they offer
    quick: dict[str, str] = {}  # quick fields, verbatim
    source: SourceKind
    source_url: str | None = None
    upload_name: str | None = None  # receipt / price-list photo, kept in Tally
    upload_url: str | None = None  # the photo's Tally URL, for the vision model
    sample: SampleScan | None = None
    email: str | None = None  # never written to the repo

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError(f"not a valid email address: {value!r}")
        return value

    @property
    def has_photo(self) -> bool:
        return self.upload_name is not None

    @property
    def email_required(self) -> bool:
        # Plan 8.1: required when the source can't be checked (in person,
        # phone, no URL or photo); otherwise optional.
        if self.source in ("in_person", "phone"):
            return True
        return self.source == "lab_staff" or (not self.source_url and not self.has_photo)

    @property
    def display_name(self) -> str:
        return self.lab_name or self.lab_slug or "unnamed lab"


def _answer_map(payload: dict[str, object]) -> tuple[dict[str, str], dict[str, str]]:
    """(answers, upload_urls), both keyed by lowercase question label,
    from a Tally payload.

    Current payloads carry only ``questionId`` and ``answer``; the page's
    ``questions`` list (attached by ``fetch_submissions``) maps ids to
    titles, including the titles of grouped fields. Choice answers are a
    list of option label strings; upload answers a list of file objects.
    """
    answers: dict[str, str] = {}
    upload_urls: dict[str, str] = {}
    titles: dict[str, str] = {}
    raw_questions = payload.get("questions")
    if isinstance(raw_questions, list):
        for question in raw_questions:
            if not isinstance(question, dict):
                continue
            title = question.get("title")
            if isinstance(question.get("id"), str) and isinstance(title, str):
                titles[question["id"]] = title
            fields = question.get("fields")
            if isinstance(fields, list):
                for field in fields:
                    if (
                        isinstance(field, dict)
                        and isinstance(field.get("uuid"), str)
                        and isinstance(field.get("title"), str)
                    ):
                        titles[field["uuid"]] = field["title"]
    raw = payload.get("answers") or payload.get("responses")
    if not isinstance(raw, list):
        return answers, upload_urls
    for answer in raw:
        if not isinstance(answer, dict):
            continue
        label = answer.get("questionLabel") or answer.get("fieldName")
        if not label and isinstance(answer.get("questionId"), str):
            label = titles.get(answer["questionId"])
        if not label:
            continue
        value: object = None
        for key in ("formattedAnswer", "value", "answer"):
            candidate = answer.get(key)
            if isinstance(candidate, str) and candidate:
                value = candidate
                break
            if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                value = str(candidate)
                break
            if isinstance(candidate, list) and candidate:
                value = candidate
                break
        # Labels carry the form's punctuation ("Which lab?"); answers
        # and upload urls are keyed by the same normalized label.
        key = str(label).strip().lower().rstrip("?").strip()
        if isinstance(value, str):
            answers[key] = value
        elif isinstance(value, list):
            # Choice answers arrive as a list of option label strings.
            if value and all(isinstance(item, str) for item in value):
                answers[key] = ", ".join(value)
                continue
            # Upload answers: keep the file name when we can read one,
            # and its URL for the vision model.
            first = value[0]
            if isinstance(first, dict):
                if isinstance(first.get("name"), str):
                    answers[key] = first["name"]
                if isinstance(first.get("url"), str) and first["url"]:
                    upload_urls[key] = first["url"]
    return answers, upload_urls


_SOURCE_LABELS: dict[str, SourceKind] = {
    "lab website": "website",
    "price list or receipt": "price_list",
    "price list": "price_list",
    "receipt": "receipt",
    "in person": "in_person",
    "phone": "phone",
    "i work at / own this lab": "lab_staff",
    "i work at or own this lab": "lab_staff",
}

_SOURCE_REQUIRES_PHOTO = {"price_list", "receipt"}


def parse_submission(payload: dict[str, object]) -> Submission:
    """Parse one Tally submission payload into a Submission.

    Raises ValueError when a required field is missing or unknown; the
    pipeline reports that instead of drafting from a misread submission.
    """
    a, upload_urls = _answer_map(payload)

    def need(label: str) -> str:
        value = a.get(label)
        if not value:
            # Keys only: values can hold the submitter's email.
            raise ValueError(
                f"submission {payload.get('id')!r}: missing answer {label!r}"
                f" (parsed answers: {sorted(a)})"
            )
        return value

    sub_id = payload.get("id")
    if not isinstance(sub_id, str) or not sub_id:
        raise ValueError("submission payload without an id")

    kind_raw = need("new lab or update").strip().lower()
    if "update" in kind_raw:
        kind = "update"
    elif "new" in kind_raw:
        kind = "new"
    else:
        raise ValueError(f"submission {sub_id}: unknown kind {kind_raw!r}")

    date_raw = need("date seen")
    try:
        date_seen = dt.date.fromisoformat(date_raw.strip()[:10])
    except ValueError as exc:
        raise ValueError(f"submission {sub_id}: bad date seen {date_raw!r}") from exc

    source_raw = need("where did this come from").strip().lower()
    # Choice answers may carry an option id instead of the label text.
    source = _SOURCE_LABELS.get(source_raw)
    if source is None:
        for label, kind2 in _SOURCE_LABELS.items():
            if label in source_raw:
                source = kind2
                break
    if source is None:
        raise ValueError(f"submission {sub_id}: unknown source {source_raw!r}")

    source_url = a.get("source url") or a.get("lab website url")
    for label in ("price list or receipt photo", "photo of price list or receipt", "upload"):
        if a.get(label):
            upload_name = a[label]
            upload_url = upload_urls.get(label)
            break
    else:
        upload_name = None
        upload_url = None
    if source in _SOURCE_REQUIRES_PHOTO and not upload_name:
        upload_name = a.get("photo")
        upload_url = upload_urls.get("photo")

    sample: SampleScan | None = None
    if a.get("which scan option") or a.get("pixel width"):
        pixels = None
        try:
            pixels = (int(a["pixel width"]), int(a["pixel height"]))
        except (KeyError, ValueError):
            pixels = None
        file_type: FileType | None = None
        raw_type = (a.get("file type") or "").strip().lower()
        if raw_type in ("jpeg", "jpg"):
            file_type = "jpeg"
        elif raw_type in ("tiff", "tif"):
            file_type = "tiff"
        elif raw_type == "raw":
            file_type = "raw"
        bit_depth_raw = (a.get("bit depth") or "").strip()
        bit_depth: Literal[8, 16] | None = None
        if bit_depth_raw in ("8", "8-bit", "24-bit", "24"):
            bit_depth = 8
        elif bit_depth_raw in ("16", "16-bit", "48-bit", "48"):
            bit_depth = 16
        sample = SampleScan(
            option_label=a.get("which scan option") or None,
            pixels=pixels,
            file_type=file_type,
            bit_depth=bit_depth,
            uploaded=bool(a.get("sample scan file") or a.get("upload")),
        )

    email = a.get("email") or None
    if email is not None:
        email = email.strip()

    quick_labels = (
        "service",
        "price",
        "per roll or per frame",
        "does the price include developing",
        "file size",
    )
    quick = {label: a[label] for label in quick_labels if a.get(label)}

    lab_slug = a.get("which lab") or a.get("lab")
    lab_name = a.get("lab name") or None

    return Submission(
        id=sub_id,
        date_seen=date_seen,
        kind=kind,  # type: ignore[arg-type]
        lab_name=lab_name if kind == "new" else None,
        lab_slug=lab_slug if kind == "update" else None,
        changes=need("what changed / what they offer"),
        quick=quick,
        source=source,
        source_url=source_url,
        upload_name=upload_name,
        upload_url=upload_url,
        sample=sample,
        email=email,
    )
