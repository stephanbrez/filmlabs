"""One-off migration (plan 9, Phase 2c step 3): move `pixels` and
`file_size_mb` into `resolution`, convert total-bit `bit_depth` values
to per channel (24 -> 8, 48 -> 16) and drop the redundant bit_depth on
JPEG options (D1 makes it 8-bit anyway).

Line-based on purpose: it rewrites the lab YAMLs in place while keeping
their comments and key order, which a YAML round-trip would destroy.
The validator and the test suite check the result.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BIT_DEPTH_MAP = {"24": "8", "48": "16"}

PIXELS_INLINE = re.compile(r"^(\s*)pixels:\s*\[\s*(\d+)\s*,\s*(\d+)\s*\]\s*$")
PIXELS_BLOCK = re.compile(r"^(\s*)pixels:\s*$")
FILE_SIZE = re.compile(r"^(\s*)file_size_mb:\s*([0-9.]+)\s*$")
BIT_DEPTH = re.compile(r"^(\s*)bit_depth:\s*(\d+)\s*$")
FILE_TYPE = re.compile(r"^(\s*)file_type:\s*(\w+)\s*$")


def migrate_text(text: str) -> str:
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    pending: tuple[int, dict[str, str]] | None = None  # (indent, measures in order)
    block_file_type: str | None = None

    def flush() -> None:
        nonlocal pending
        if pending is None:
            return
        indent, measures = pending
        out.append(f"{' ' * indent}resolution:\n")
        for key, value in measures.items():
            out.append(f"{' ' * (indent + 2)}{key}: {value}\n")
        pending = None

    i = 0
    while i < len(lines):
        line = lines[i]
        indent = len(line) - len(line.lstrip())
        if (match := FILE_TYPE.match(line)) :
            block_file_type = match.group(2)
            out.append(line)
            i += 1
            continue
        if match := PIXELS_INLINE.match(line):
            w, h = match.group(2), match.group(3)
            indent_ = len(match.group(1))
            measures = pending[1] if pending and pending[0] == indent_ else {}
            measures.setdefault("pixels", f"[{w}, {h}]")
            pending = (indent_, measures)
            i += 1
            continue
        if match := PIXELS_BLOCK.match(line):
            indent_ = len(match.group(1))
            items: list[str] = []
            j = i + 1
            while j < len(lines) and re.match(r"^\s*-\s*\d+\s*$", lines[j]):
                items.append(lines[j].strip().lstrip("- ").strip())
                j += 1
            if len(items) >= 2:
                measures = pending[1] if pending and pending[0] == indent_ else {}
                measures.setdefault("pixels", f"[{items[0]}, {items[1]}]")
                pending = (indent_, measures)
                i = j
                continue
            out.append(line)  # not a pixel pair; leave untouched
            i += 1
            continue
        if match := FILE_SIZE.match(line):
            indent_ = len(match.group(1))
            value = match.group(2)
            measures = pending[1] if pending and pending[0] == indent_ else {}
            measures.setdefault("file_size_mb", value)
            pending = (indent_, measures)
            i += 1
            continue
        if match := BIT_DEPTH.match(line):
            indent_, value = match.groups()
            if block_file_type == "jpeg":
                i += 1  # D1: baseline JPEG is 8-bit; the field is redundant
                continue
            mapped = BIT_DEPTH_MAP.get(value, value)
            out.append(f"{indent_}bit_depth: {mapped}\n")
            i += 1
            continue
        if pending is not None and indent <= pending[0]:
            flush()
        out.append(line)
        i += 1
    flush()
    return "".join(out)


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/labs")
    changed = 0
    for path in sorted(root.glob("*.yaml")):
        original = path.read_text(encoding="utf-8")
        migrated = migrate_text(original)
        if migrated != original:
            path.write_text(migrated, encoding="utf-8")
            changed += 1
            print(f"migrated {path}")
    print(f"{changed} file(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
