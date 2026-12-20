# Drafting step (plan 8.2 step 2): the only AI step. An AI model turns
# the free text into a proposed YAML change, following the modelling
# rules in 6.6 (given to it in full). It never decides whether data is
# correct; the validator and the flags (8.2.3) do.

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .submission import Submission

LlmFn = Callable[[str, str, list[str]], str]  # (system, user, image urls) -> text

# Plan 6.6, verbatim in substance: whoever writes a lab file — people,
# migration, this draft — stores every lab in the same shape.
MODELLING_RULES = """\
1. Record what the lab sells, as it sells it. A bundle is one option with
   `includes_dev: true`; a scan sold on its own is `includes_dev: false`.
   Don't split a bundle into dev + scan in the file, and don't combine
   separate prices into a bundle; the site does that.
2. One product = one option. If the lab lists the same scan at different
   prices for 35mm and 120, or for C-41 and B&W, that's one option with
   variants, not two options with the same label.
3. Developing is always under `developing`, even when the lab only
   mentions it inside a bundle price list, if a separate develop-only
   price is published.
4. Use the lab's own label, made unique within the lab; put the file size
   in the label only if the lab does.
5. Size goes in `resolution`, in the lab's own units, never only in the
   label and never converted by hand. If the lab gives no measurable
   size, say what it does give in `not_published`. Record `file_type` and
   `bit_depth` (per channel; labs saying "24-bit" mean 8, "48-bit" means
   16) whenever the lab states them. A size given for 35mm stays a 35mm
   size; don't work out a 120 size yourself.
6. A per-frame price makes a scan a specialty scan: standard pricing is
   per roll; anything priced per frame goes in `specialty_scans`, never
   in `roll_scans`, even when it looks like a roll product.
7. Per-roll surcharges the file has no field for (push/pull, sleeving,
   mounting…) go in the lab's `notes` list, one short bullet per item,
   worded as the lab states them.
   `unclear` is for what the submission itself leaves ambiguous, not
   for what the file has no field for.
Price rules:
- Every price is a list of dated readings, newest first:
  `price: [{amount: 18, date: YYYY-MM-DD, source: {...}}]`.
  Use the submission's "date seen" as the date. Amounts are plain numbers
  in the city's currency. `kind: from` only when the lab itself publishes
  a minimum ("from $8").
- The source of a price reading: for a website source
  `{type: website, url: <the source url>}`; for a price list, receipt, in
  person, phone or lab-staff source `{type: <that type>, submission:
  <the submission id>}`. A contributor's sample file is a `resolution`
  source: `{type: sample_file, submission: <the submission id>}`.
- When updating: keep every existing price reading and every other
  existing field; prepend the new reading to the existing list (newest
  first). Never delete data you were not asked to change.
- Formats are strings ("120", not 120). Frame sizes: "645", 6x6, 6x7,
  6x8, 6x9, 6x12, 6x17, or all/unknown, always strings where quoted.
- Fields you don't know: leave them out. Never guess. Anything the
  submission says unclearly (per roll or per frame, includes developing
  or not, which option a price belongs to) goes in `unclear`."""


OUTPUT_SHAPE = """\
Output ONLY a JSON object with exactly these keys:
{
  "action": "update" or "new_lab",
  "lab": { ... the complete lab mapping in the schema above ... },
  "unclear": ["...", ...],   // things the submission leaves unclear
  "notes": "one short paragraph for the pull request"
}
Never include the submitter's email address, name or any other personal
information anywhere in the output. Never mention the submitter in
`notes` as a person ("a contributor said…", not names or emails)."""


class Draft(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    action: Literal["update", "new_lab"]
    lab: dict[str, object]
    unclear: list[str] = []
    notes: str = ""

    @property
    def slug(self) -> str:
        from ..schema import slugify

        name = self.lab.get("name")
        return slugify(name) if isinstance(name, str) else "unnamed-lab"


def _strip_fence(text: str) -> str:
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    return match.group(1) if match else text.strip()


def draft_change(
    sub: Submission,
    current_yaml: str | None,
    lab_names: list[str],
    equipment_ids: list[str],
    llm: LlmFn,
) -> Draft:
    """One model call: submission + context -> a proposed lab mapping."""
    system = f"""\
You draft lab-file changes for filmlabs, a film photo lab price index.
The data format is the Pydantic schema summarized below; the modelling
rules are binding.

{MODELLING_RULES}

{OUTPUT_SHAPE}"""

    parts = [f"Submission id: {sub.id}", f"Date seen: {sub.date_seen.isoformat()}"]
    if sub.kind == "update":
        parts.append(f"Kind: update of the lab file chosen as {sub.lab_slug!r}")
    else:
        parts.append(f"Kind: new lab, name as given: {sub.lab_name!r}")
        if lab_names:
            parts.append(
                "Existing labs (a new lab with a similar name may be a duplicate; "
                "if it clearly is the same lab, treat the submission as an update "
                "of that lab): " + ", ".join(lab_names)
            )
    parts.append(f"Source of the information: {sub.source}")
    if sub.source_url:
        parts.append(f"Source URL: {sub.source_url}")
    if sub.upload_name:
        if sub.upload_url:
            parts.append(
                "The price list or receipt photo is attached to this message; "
                "read the products and prices from it and treat it as the "
                "submission's source."
            )
        else:
            parts.append(
                "A price list or receipt photo was uploaded (kept in Tally, not in the repo)."
            )
    parts.append("What changed / what they offer (free text):\n" + sub.changes)
    if sub.quick:
        parts.append(
            "Quick fields, verbatim:\n" + "\n".join(f"- {k}: {v}" for k, v in sub.quick.items())
        )
    if sub.sample:
        sample = sub.sample
        parts.append(
            "Sample scan from a file this person received from the lab"
            + (f" (of the option {sample.option_label!r})" if sample.option_label else "")
            + ":"
        )
        if sample.pixels:
            parts.append(f"- pixels: {sample.pixels[0]} x {sample.pixels[1]}")
        if sample.file_type:
            parts.append(f"- file type: {sample.file_type}")
        if sample.bit_depth:
            parts.append(f"- bit depth: {sample.bit_depth} per channel")
        parts.append(
            "- Record these as the option's `resolution` with source "
            "{type: sample_file, submission: <the submission id>}; it counts as exact."
        )
    if current_yaml is not None:
        parts.append("The lab's current YAML file:\n```yaml\n" + current_yaml + "\n```")
    if equipment_ids:
        parts.append(
            "Valid equipment ids (use only these for `scanner` / "
            "`processing_equipment`, or leave them out): " + ", ".join(equipment_ids)
        )
    parts.append(
        "Respond with the JSON object only. The `lab` value must be the "
        "complete mapping for the lab file, valid against the schema "
        "(name, locations with the full mailing address (street, city and ZIP,"
        " never truncated) and area, developing entries, "
        "roll_scans with resolution, and so on)."
    )

    images = [sub.upload_url] if sub.upload_url else []
    text = llm(system, "\n\n".join(parts), images)
    data = json.loads(_strip_fence(text))
    return Draft.model_validate(data)
