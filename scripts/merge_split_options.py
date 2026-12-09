"""One-off: merge roll-scan options split by format or process (plan 6.6).

Groups a lab's roll_scans by label and rebuilds each group as one option
with variants, keeping every price reading and source unchanged. Reads
and writes the YAML files in place, but only replaces the roll_scans
block, so comments elsewhere survive. Run the validator and review the
diff afterwards.
"""

from __future__ import annotations

import copy
import sys
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from filmlabs.schema import expand_lab

FrameSize = str


def reading_signature(r: dict[str, object]) -> tuple:
    return (r["amount"], r.get("kind", "exact"), r["date"], str(sorted(r["source"].items())))


def readings_key(readings: list[dict[str, object]]) -> tuple:
    return tuple(reading_signature(r) for r in readings)


def expand_all(readings: list[object]) -> list[dict[str, object]]:
    return [r for r in readings if isinstance(r, dict)]  # expanded form only


def merge_group(label: str, options: list[dict[str, object]]) -> dict[str, object]:
    """Rebuild one label group as a single option with variants."""
    base = copy.deepcopy(options[0])
    formats: list[str] = []
    processes: list[str] = []
    for o in options:
        for f in o["formats"]:
            if f not in formats:
                formats.append(f)
        for p in o["processes"]:
            if p not in processes:
                processes.append(p)
    # Every (format, process) with the readings that price it; conflicts
    # resolve to the more specific option (smaller span), which is how a
    # lab's specific listing overrides its general one.
    prices: dict[tuple[str, str], tuple] = {}
    for o in options:
        span = len(o["formats"]) * len(o["processes"])
        if o.get("variants"):
            continue  # frame-size variants handled below
        key = readings_key(o["price"])
        for f in o["formats"]:
            for p in o["processes"]:
                if (f, p) in prices and prices[(f, p)][0] != key:
                    old_span = prices[(f, p)][1]
                    if span < old_span:
                        prices[(f, p)] = (o["price"], span)
                    elif span > old_span:
                        pass
                    else:
                        sys.exit(f"{label}: conflicting prices for {f} {p}")
                else:
                    prices[(f, p)] = (o["price"], span)
    # Group (format, process) pairs by identical readings, then cover
    # each group with the fewest product-shaped variants.
    groups: dict[tuple, tuple] = {}
    for (f, p), (readings, _) in prices.items():  # insertion order = file order
        groups.setdefault(readings_key(readings), (readings, []))[1].append((f, p))
    plain_variants: list[dict[str, object]] = []
    for readings, pairs in groups.values():
        pair_set = set(pairs)
        # whole grid, one row, one column, or singletons
        if pair_set == {(f, p) for f in formats for p in processes}:
            plain_variants.append({"price": readings})
        elif len({f for f, _ in pairs}) == 1 and pair_set == {(pairs[0][0], p) for p in processes}:
            plain_variants.append({"formats": [pairs[0][0]], "price": readings})
        elif len({p for _, p in pairs}) == 1 and pair_set == {(f, pairs[0][1]) for f in formats}:
            plain_variants.append({"processes": [pairs[0][1]], "price": readings})
        else:
            for f in formats:
                row = sorted(p for ff, p in pairs if ff == f)
                if not row:
                    continue
                if len(row) == len(processes):
                    plain_variants.append({"formats": [f], "price": readings})
                else:
                    for p in row:
                        plain_variants.append({"formats": [f], "processes": [p], "price": readings})
    # Frame-size variants keep their source option's narrowing.
    frame_variants: list[dict[str, object]] = []
    for o in options:
        if not o.get("variants"):
            continue
        fmts = list(o["formats"]) if o["formats"] != formats else []
        procs = list(o["processes"]) if o["processes"] != processes else []
        for v in o["variants"]:
            variant: dict[str, object] = {}
            if fmts:
                variant["formats"] = fmts
            if procs:
                variant["processes"] = procs
            variant["frame_sizes"] = v["frame_sizes"]
            if v.get("pixels"):
                variant["pixels"] = v["pixels"]
            if v.get("file_size_mb"):
                variant["file_size_mb"] = v["file_size_mb"]
            variant["price"] = v["price"]
            frame_variants.append(variant)
    variants = plain_variants + frame_variants
    only = variants[0] if len(variants) == 1 else None
    if only and not {"formats", "processes", "frame_sizes"} & only.keys():
        base["price"] = only["price"]
    else:
        base["variants"] = variants
        base.pop("price", None)
    base["formats"] = formats
    base["processes"] = processes
    return base


def emit_price(readings: object, as_of: dict[str, object] | None) -> object:
    """Shorthand again when the single reading is exactly prices_as_of."""
    if (
        as_of
        and isinstance(readings, list)
        and len(readings) == 1
        and isinstance(readings[0], dict)
        and readings[0].get("kind", "exact") == "exact"
        and readings[0]["date"] == as_of["date"]
        and readings[0]["source"] == as_of["source"]
    ):
        amount = readings[0]["amount"]
        return int(amount) if float(amount).is_integer() else amount
    out = []
    for r in readings if isinstance(readings, list) else []:
        r = dict(r)
        if r.get("kind", "exact") == "exact":
            r.pop("kind", None)
        out.append(r)
    return out


class IndentedDumper(yaml.Dumper):
    """Block sequences indented under their key (the CRC file style)."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


def render_scans(
    scans: list[dict[str, object]], as_of: dict[str, object] | None, indent_sequences: bool
) -> str:
    cleaned: list[dict[str, object]] = []
    for scan in scans:
        s = copy.deepcopy(scan)
        if "price" in s:
            s["price"] = emit_price(s["price"], as_of)
        if "variants" in s:
            for v in s["variants"]:
                v["price"] = emit_price(v["price"], as_of)
        cleaned.append(s)
    if indent_sequences:
        text = yaml.dump(
            cleaned,
            Dumper=IndentedDumper,
            sort_keys=False,
            allow_unicode=True,
            width=100,
            default_flow_style=False,
        )
        # shift the whole root sequence under the roll_scans: key
        return "".join(
            "  " + line if line.strip() else line for line in text.splitlines(keepends=True)
        )
    return yaml.safe_dump(cleaned, sort_keys=False, allow_unicode=True, width=100)


def provenance(lab: dict[str, object]) -> list[tuple]:
    """Every price reading in the file, order-insensitive."""
    items: list[tuple] = []
    for dev in lab.get("developing") or []:
        for r in expand_all(dev["price"]):
            items.append(reading_signature(r))
    for scan in lab.get("roll_scans") or []:
        for r in expand_all(scan.get("price") or []):
            items.append(reading_signature(r))
        for v in scan.get("variants") or []:
            for r in expand_all(v["price"]):
                items.append(reading_signature(r))
        for a in scan.get("add_ons") or []:
            for r in expand_all(a["price"]):
                items.append(reading_signature(r))
    for s in lab.get("specialty_scans") or []:
        for v in s.get("variants") or []:
            for r in expand_all(v.get("price") or []):
                items.append(reading_signature(r))
    sf = lab.get("sheet_film")
    if sf and sf.get("price_per_sheet"):
        for r in expand_all(sf["price_per_sheet"]):
            items.append(reading_signature(r))
    return sorted(items)


def main() -> int:
    changed = 0
    for path in sorted(Path("data/labs").glob("*.yaml")):
        raw = yaml.safe_load(path.read_text())
        as_of = raw.get("prices_as_of")
        lab = expand_lab(copy.deepcopy(raw))
        before = provenance(lab)
        scans = lab.get("roll_scans") or []
        groups: dict[str, list[dict[str, object]]] = defaultdict(list)
        for scan in scans:
            groups[scan["label"]].append(scan)
        merged: list[dict[str, object]] = []
        for scan in scans:
            if scan["label"] not in [s["label"] for s in merged] and len(groups[scan["label"]]) > 1:
                merged.append(merge_group(scan["label"], groups[scan["label"]]))
            elif len(groups[scan["label"]]) == 1:
                merged.append(scan)
        lab["roll_scans"] = merged
        after = provenance(lab)
        # Set semantics: merging identical duplicate readings (the same
        # add-on listed once per split option) is the point of the merge.
        if set(before) != set(after):
            lost = sorted(set(before) - set(after))
            sys.exit(f"{path.name}: price readings changed — aborting: {lost}")
        if merged == scans:
            continue
        # Replace only the roll_scans block in the text.
        text = path.read_text()
        lines = text.splitlines(keepends=True)
        start = next(i for i, line in enumerate(lines) if line.startswith("roll_scans:"))
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " -"):
            end += 1
        block_lines = lines[start:end]
        tail: list[str] = []
        while block_lines and not block_lines[-1].strip():
            tail.append(block_lines.pop())
        block = "".join(block_lines)
        indent_sequences = any(line.startswith("  - ") for line in block.splitlines())
        new_block = render_scans(merged, as_of, indent_sequences)
        if not new_block.endswith("\n"):
            new_block += "\n"
        path.write_text(
            "".join(lines[:start])
            + "roll_scans:\n"
            + new_block
            + "".join(tail)
            + "".join(lines[end:])
        )
        changed += 1
        print(f"{path.name}: merged {len(scans) - len(merged)} option(s)")
    print(f"{changed} file(s) rewritten")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
