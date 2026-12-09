"""The scan-size audit (plan 9, Phase 2c step 2; measures per Phase 2e).

Prints, per lab and option, the 6.5.3 measures per format — largest
print, detail level, effective DPI — with megapixels, confidence, rule
used and depth, plus coverage: the share of option x format pairs with a
known size, split by confidence. CI posts the summary on every pull
request that touches data/.
"""

from __future__ import annotations

from pathlib import Path

from . import derive
from .schema import Lab, RollScan
from .validate import Report, _load_city, _load_equipment, _load_labs

_CONFIDENCES = ("exact", "converted", "estimated", "range", "unknown")


def _range_text(low: float | None, high: float | None) -> str:
    if low is None:
        return "no size"
    if high is None:
        return f"{low:.1f} MP"
    return f"{low:.1f}-{high:.1f} MP"


def _print_text(resolution: derive.Resolution) -> str:
    """Largest print as shown (plan 2.2): "Prints to 8×10–11×14",
    "Online only", or "Below online size" without a standard print."""
    if resolution.print_size is None:
        if resolution.online:
            return "Online only"
        if resolution.online is False:
            return "Below online size"
        return "no print"  # no size at all
    low = derive.PRINT_LABEL[resolution.print_size]
    if resolution.print_size_high is not None:
        return f"Prints to {low}-{derive.PRINT_LABEL[resolution.print_size_high]}"
    return f"Prints to {low}"


def _option_lines(scan: RollScan) -> list[str]:
    lines: list[str] = []
    for film_format in scan.formats:
        resolution = derive.resolution_for(scan, film_format)
        bits: list[str] = []
        if resolution.mp is not None:
            bits.append(_range_text(resolution.mp, resolution.mp_high))
        bits.append(_print_text(resolution))
        detail = resolution.detail
        if detail is not None and resolution.confidence == derive.ESTIMATED:
            detail = f"≈{detail}"
        bits.append(detail or "no detail measure")
        if resolution.effective_dpi is not None:
            bits.append(f"{round(resolution.effective_dpi):,} DPI")
        if resolution.rule:
            bits.append(resolution.rule)
        if resolution.depth:
            bits.append(resolution.depth)
        line = f"    {film_format}: " + " · ".join(bits)
        flags: list[str] = []
        if resolution.depth_warning:
            flags.append(f"D3: {resolution.depth_warning}")
        spec = scan.resolution
        if spec is not None and spec.not_published:
            flags.append(f"not published ({spec.not_published})")
        if flags:
            line += "  ⚠ " + "; ".join(flags)
        lines.append(line)
    return lines


def audit_all(data_dir: Path) -> str:
    """The full audit as text; never fails on data problems (that is the
    validator's job)."""
    validation = Report()
    city = _load_city(data_dir, validation)
    equipment = _load_equipment(data_dir, validation)
    labs: list[tuple[str, Lab]] = []
    if city is not None:
        labs = _load_labs(data_dir / "labs", city, equipment, validation)

    lines: list[str] = ["# Scan size audit", ""]
    totals = dict.fromkeys(_CONFIDENCES, 0)
    total_pairs = 0
    for slug, lab in labs:
        lab_pairs = 0
        lab_counts = dict.fromkeys(_CONFIDENCES, 0)
        lab_lines: list[str] = []
        for scan in lab.roll_scans:
            lab_lines.append(f"  {scan.label}")
            for film_format in scan.formats:
                resolution = derive.resolution_for(scan, film_format)
                lab_pairs += 1
                lab_counts[resolution.confidence] += 1
            lab_lines.extend(_option_lines(scan))
        total_pairs += lab_pairs
        for confidence in _CONFIDENCES:
            totals[confidence] += lab_counts[confidence]
        coverage = (
            f"coverage: {lab_pairs - lab_counts['unknown']}/{lab_pairs} sized "
            f"(exact {lab_counts['exact']}, converted {lab_counts['converted']}, "
            f"estimated {lab_counts['estimated']}, range {lab_counts['range']}, "
            f"unknown {lab_counts['unknown']})"
        )
        lines.append(f"## labs/{slug}.yaml — {lab.name}")
        if lab_lines:
            lines.extend(lab_lines)
        lines.append(f"  {coverage}")
        lines.append("")
    lines.append(
        f"**Total: {total_pairs - totals['unknown']}/{total_pairs} option x format "
        "pairs sized (exact {exact}, converted {converted}, estimated {estimated}, "
        "range {range}, unknown {unknown})**".format(
            exact=totals["exact"],
            converted=totals["converted"],
            estimated=totals["estimated"],
            range=totals["range"],
            unknown=totals["unknown"],
        )
    )
    return "\n".join(lines) + "\n"
