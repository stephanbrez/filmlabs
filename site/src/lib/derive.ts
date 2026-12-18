// Calculated values, ported from src/filmlabs/derive.py (plan 6.5).
// Both sides implement the same rules; the Python side is the tested
// reference, the Python tests in tests/unit/test_derive.py pin the
// behaviour this file must match.
import type {
  Developing,
  FilmFormat,
  Lab,
  PriceKind,
  PriceReading,
  Process,
  ResolutionSpec,
  RollFormat,
  RollScan,
  ScanVariant,
} from "./types";

type FrameSizeValue = ScanVariant["frame_sizes"][number];

// Scan levels (plan 6.5.3): three measures, all from the frame's pixel
// dimensions, kept separate and never merged (they replace the retired
// S/M/L/XL classes).

// 1. Online level: the short side must reach the width Instagram
// displays. Source: Instagram Help Center, "Image resolution of photos
// you share on Instagram" — "If you share a photo at a higher
// resolution, we size it down to a width of 1080 pixels."
// https://help.instagram.com/1631821640426723
export const ONLINE_WIDTH_PX = 1080;

// 3. Detail captured. Full-detail reference DPI (R): the scanning
// resolution that captures most of what a negative holds. Source:
// R.N. Clark, "Scanner Detail" (https://clarkvision.com/articles/scandetail/):
// drum scans of fine-grained film show "only a slight increase in detail
// from 4000 to 6000 DPI", and a 4000 dpi scan "come[s] close but does not
// get all the detail on the film". So 4000 DPI captures most of what a
// negative holds.
export const DETAIL_REFERENCE_DPI = 4000;

export function currentPrice(readings: PriceReading[]): PriceReading {
  return readings[0];
}

export function priceChange(readings: PriceReading[]): number | null {
  if (readings.length < 2) return null;
  return currentPrice(readings).amount - readings[1].amount;
}

export function priceKind(...readings: (PriceReading[] | undefined)[]): PriceKind {
  return readings.some((r) => r && currentPrice(r).kind === "from") ? "from" : "exact";
}

// Nominal image area per frame in mm (short side, long side); plan 6.5.2.
export const FRAME_MM: Record<string, [number, number]> = {
  "35mm": [24, 36],
  "645": [41.5, 56],
  "6x6": [56, 56],
  "6x7": [56, 69.5],
  "6x8": [56, 76],
  "6x9": [56, 84],
  "6x12": [56, 112],
  "6x17": [56, 168],
};

/** The FRAME_MM key for a format and frame size; null without geometry.
 * 120 without a frame size uses 6x6 (smallest MP for a short side). */
function frameKey(format: string, frameSize: string | null): string | null {
  if (format === "120") return frameSize && frameSize in FRAME_MM ? frameSize : "6x6";
  return format in FRAME_MM ? format : null;
}

function frameAspect(key: string): number {
  const [short, long] = FRAME_MM[key];
  return long / short;
}

function aspectMatches(published: number, frame: number): boolean {
  return Math.abs(published - frame) / frame <= 0.05;
}

/** Normalise a stored bit depth to bits per channel (plan 6.2); the
 * total-bit values stay readable until the Phase 2c data migration. */
export function bitsPerChannel(bitDepth: number | null | undefined): number | null {
  if (bitDepth == null) return null;
  return bitDepth === 24 ? 8 : bitDepth === 48 ? 16 : bitDepth;
}

/** Depth levels for display and the depth filter, lowest to highest
 * (plan 6.5.2); "TIFF, depth unknown" counts as 8-bit TIFF for filters. */
export const DEPTH_LEVELS = ["8-bit JPEG", "8-bit TIFF", "16-bit TIFF / raw"] as const;

export const CONFIDENCES = ["exact", "converted", "estimated", "range", "unknown"] as const;
export type Confidence = (typeof CONFIDENCES)[number];

// Detail levels (plan 6.5.3). "Beyond 35mm" applies to 120 only,
// "Partial detail" to 35mm only; rank orders them for "biggest scan".
export const DETAIL_FULL = "Full detail";
export const DETAIL_BEYOND_35MM = "Beyond 35mm";
export const DETAIL_LESS_THAN_35MM = "Less detail than a 35mm scan";
export const DETAIL_PARTIAL = "Partial detail";

export const DETAIL_RANK: Record<string, number> = {
  [DETAIL_FULL]: 2,
  [DETAIL_BEYOND_35MM]: 1,
  [DETAIL_LESS_THAN_35MM]: 0,
  [DETAIL_PARTIAL]: 0,
};

// 35mm full-detail pixels (P35, plan 6.5.3): a 35mm frame at R, the
// minimum megapixels for "Beyond 35mm" on 120.
export const P35_MP =
  ((FRAME_MM["35mm"][0] * DETAIL_REFERENCE_DPI) / 25.4) *
  ((FRAME_MM["35mm"][1] * DETAIL_REFERENCE_DPI) / 25.4) /
  1_000_000;

/** Frame area at the reference DPI: the megapixels a frame needs for
 * "Full detail" (plan 6.5.3). Null without frame geometry. */
export function fullDetailMp(format: string, frameSize: string | null = null): number | null {
  const key = frameKey(format, frameSize);
  if (key == null) return null;
  const [shortMm, longMm] = FRAME_MM[key];
  return (
    ((shortMm * DETAIL_REFERENCE_DPI) / 25.4) * ((longMm * DETAIL_REFERENCE_DPI) / 25.4) / 1e6
  );
}

export interface ScanResolution {
  mp: number | null; // lower reading; the one that decides (plan 6.5.2)
  mp_high: number | null; // upper reading of a range, else null
  confidence: Confidence;
  rule: string | null; // the S-rule used, "S1".."S8"; null without a spec
  depth: string | null; // "8-bit JPEG", "16-bit TIFF", "raw", ...
  depth_level: number | null; // index into DEPTH_LEVELS; null = unknown
  depth_warning: string | null; // D3 bytes-per-pixel outside both bands
  pixels: [number, number] | null;
  online: boolean | null; // short side >= ONLINE_WIDTH_PX; null = no size
  print_size: [number, number] | null; // largest standard print at 300 DPI
  print_size_high: [number, number] | null; // upper reading, ranges only
  effective_dpi: number | null; // lower per-axis DPI from the negative
  detail: string | null; // a DETAIL_* level; null without a size
}

type SizeParts = [number | null, number | null, Confidence, string | null, [number, number] | null];

/** Size rules S1-S8, first match wins (plan 6.5.2). */
function sizeFromSpec(
  spec: ResolutionSpec,
  frameKey_: string | null,
  includes35mm: boolean,
  fileType: string | null,
  depthBits: number | null,
): SizeParts {
  if (frameKey_ == null) return [null, null, "unknown", null, null];
  const aspect = frameAspect(frameKey_);
  if (spec.pixels != null) {
    // S1, then S4 for a different shape.
    const [w, h] = spec.pixels;
    const publishedAspect = Math.max(w, h) / Math.min(w, h);
    const mp = (w * h) / 1_000_000;
    if (aspectMatches(publishedAspect, aspect)) return [mp, null, "exact", "S1", spec.pixels];
    // S4: keep the published short side, apply this frame's aspect.
    const short = Math.min(w, h);
    return [(short * (short * aspect)) / 1_000_000, null, "estimated", "S4", null];
  }
  if (spec.megapixels != null) {
    // S1: a bare megapixels value is read as 35mm-shaped (3:2).
    const short = Math.sqrt((spec.megapixels * 1_000_000) / 1.5);
    if (aspectMatches(1.5, aspect))
      return [spec.megapixels, null, "exact", "S1", [Math.round(short), Math.round(short * 1.5)]];
    return [(short * (short * aspect)) / 1_000_000, null, "estimated", "S4", null];
  }
  if (spec.short_side_px != null) {
    // S2: applies to every frame size; the short side is shared.
    const long = spec.short_side_px * aspect;
    return [
      (spec.short_side_px * long) / 1_000_000,
      null,
      "converted",
      "S2",
      [spec.short_side_px, Math.round(long)],
    ];
  }
  if (spec.long_side_px != null) {
    // S5: converted for the shape the lab describes, else estimated (S4).
    const long = spec.long_side_px;
    const [shortMm, longMm] = FRAME_MM[frameKey_];
    if (aspectMatches(aspect, 1.5)) {
      const short = (long * shortMm) / longMm;
      return [(short * long) / 1_000_000, null, "converted", "S5", [Math.round(long), Math.round(short)]];
    }
    if (includes35mm) {
      const short35 = long / 1.5;
      return [(short35 * (short35 * aspect)) / 1_000_000, null, "estimated", "S5", null];
    }
    const short = (long * shortMm) / longMm;
    return [(short * long) / 1_000_000, null, "converted", "S5", [Math.round(short), Math.round(long)]];
  }
  if (spec.dpi != null) {
    // S3: each side = DPI x mm / 25.4.
    const [shortMm, longMm] = FRAME_MM[frameKey_];
    const w = (spec.dpi * longMm) / 25.4;
    const h = (spec.dpi * shortMm) / 25.4;
    return [(w * h) / 1_000_000, null, "converted", "S3", [Math.round(w), Math.round(h)]];
  }
  if (spec.file_size_mb != null) {
    if (fileType === "tiff") {
      // S6: uncompressed TIFF; depth known gives one estimated reading,
      // unknown depth a range of both readings (the lower decides).
      if (depthBits != null) {
        const bpp = depthBits === 8 ? 3 : 6;
        return [spec.file_size_mb / bpp, null, "estimated", "S6", null];
      }
      return [spec.file_size_mb / 6, spec.file_size_mb / 3, "range", "S6", null];
    }
    // S7: JPEG or raw file size never sets size (compression varies).
    return [null, null, "unknown", "S7", null];
  }
  return [null, null, "unknown", "S8", null]; // S8: nothing measurable
}

/** Depth rules D1-D5 (plan 6.5.2). */
function depthOf(
  fileType: string | null,
  depthBits: number | null,
  mpExact: number | null,
  fileSizeMb: number | null,
): [string | null, number | null, string | null] {
  if (fileType === "jpeg") return ["8-bit JPEG", 0, null]; // D1
  if (depthBits != null) {
    // D2
    if (fileType === "tiff") return [`${depthBits}-bit TIFF`, depthBits === 8 ? 1 : 2, null];
    return [`${depthBits}-bit`, depthBits === 8 ? 1 : 2, null];
  }
  if (fileType === "raw") return ["raw", 2, null]; // D4
  if (fileType === "tiff") {
    if (mpExact != null && fileSizeMb != null) {
      // D3: bytes per pixel, ±15% covers MB vs MiB and file headers.
      const bpp = fileSizeMb / mpExact;
      if (bpp >= 2.55 && bpp <= 3.45) return ["8-bit TIFF", 1, null];
      if (bpp >= 5.1 && bpp <= 6.9) return ["16-bit TIFF", 2, null];
      return [
        null,
        null,
        `TIFF bytes per pixel ${bpp.toFixed(2)} fits neither 8- nor 16-bit (likely a compressed TIFF or a data error)`,
      ];
    }
    return ["TIFF, depth unknown", 1, null]; // D5; lower reading for filters
  }
  return [null, null, null]; // no file_type: depth unknown
}

/** (short, long) px of the frame, from the published dimensions when
 * they are known, else the lower megapixels laid out on the frame's
 * aspect (plan 6.5.3). The mp-derived dimensions are unrounded; pass
 * exact=false for a converted reading so its rounded pixel dims don't
 * shift the effective DPI. Null without a size or geometry. */
function framePx(
  mpLow: number | null,
  pixels: [number, number] | null,
  key: string | null,
  exact = true,
): [number, number] | null {
  if (mpLow == null || key == null) return null;
  if (pixels != null && exact) {
    return [Math.min(pixels[0], pixels[1]), Math.max(pixels[0], pixels[1])];
  }
  const aspect = frameAspect(key);
  const short = Math.sqrt((mpLow * 1e6) / aspect);
  return [short, short * aspect];
}

/** Lower per-axis DPI (plan 6.5.3): each axis's pixels over the frame's
 * mm on that axis. */
function effectiveDpiOf(dims: [number, number], key: string): number {
  const [shortMm, longMm] = FRAME_MM[key];
  return Math.min(dims[0] / (shortMm / 25.4), dims[1] / (longMm / 25.4));
}

/** Detail captured from the negative (plan 6.5.3). The 120 levels
 * compare against a full 35mm scan (P35); 35mm below R is "Partial
 * detail". Needs both a size and frame geometry. */
function detailLevel(mpLow: number | null, dpi: number | null, format: string): string | null {
  if (mpLow == null || dpi == null) return null;
  // 1e-9 absorbs float error (a 4000 DPI scan converts to 3999.9999...).
  if (dpi >= DETAIL_REFERENCE_DPI - 1e-9) return DETAIL_FULL;
  if (format === "120") return mpLow >= P35_MP ? DETAIL_BEYOND_35MM : DETAIL_LESS_THAN_35MM;
  return DETAIL_PARTIAL;
}

export function deriveResolution(
  spec: ResolutionSpec | null,
  format: string,
  scopeFormats: string[],
  fileType: string | null,
  bitDepth: number | null | undefined,
  frameSize: string | null = null,
): ScanResolution {
  const depthBits = bitsPerChannel(bitDepth);
  const includes35mm = scopeFormats.includes("35mm");
  const key = frameKey(format, frameSize);
  const [mpLow, mpHigh, confidence, rule, pixels] = sizeFromSpec(
    spec ?? { not_published: "n/a" },
    key,
    includes35mm,
    fileType,
    depthBits,
  );
  const effConfidence = spec == null ? "unknown" : confidence;
  const effRule = spec == null ? null : rule;
  const mpExact = effConfidence === "exact" ? mpLow : null;
  const [depth, depthLevel, depthWarning] = depthOf(
    fileType,
    depthBits,
    mpExact,
    spec?.file_size_mb ?? null,
  );
  const dims = framePx(mpLow, pixels, key, effConfidence === "exact");
  const online = dims ? dims[0] >= ONLINE_WIDTH_PX : null;
  const printSize = dims ? largestStandardPrint([Math.round(dims[0]), Math.round(dims[1])], 300) : null;
  let printSizeHigh: [number, number] | null = null;
  if (mpHigh != null && key != null) {
    const highDims = framePx(mpHigh, null, key);
    if (highDims) {
      printSizeHigh = largestStandardPrint([Math.round(highDims[0]), Math.round(highDims[1])], 300);
    }
  }
  const dpi = dims && key != null ? effectiveDpiOf(dims, key) : null;
  return {
    mp: mpLow,
    mp_high: mpHigh,
    confidence: effConfidence,
    rule: effRule,
    depth,
    depth_level: depthLevel,
    depth_warning: depthWarning,
    pixels,
    online,
    print_size: printSize,
    print_size_high: printSizeHigh,
    effective_dpi: dpi,
    detail: detailLevel(mpLow, dpi, format),
  };
}

/** A variant covers the format and frame size (plan 6.2). */
function variantMatches(v: ScanVariant, format: string, frameSize: string | null): boolean {
  if (v.formats != null && !v.formats.includes(format as RollFormat)) return false;
  return frameSize === null || v.frame_sizes.includes(frameSize as FrameSizeValue) || v.frame_sizes.includes("all");
}

/** The resolution spec for a job: a matching variant's spec replaces the
 * option's (plan 6.2). Without a frame size, the option's spec wins,
 * else the variant reading with the smallest MP (never overstates). */
function specFor(
  scan: RollScan,
  format: string,
  frameSize: string | null,
): [ResolutionSpec | null, string[]] {
  const matching: [ResolutionSpec, string[]][] = [];
  for (const v of scan.variants ?? []) {
    if (v.resolution != null && variantMatches(v, format, frameSize)) {
      matching.push([v.resolution, v.formats ?? scan.formats]);
    }
  }
  if (frameSize != null && matching.length) return matching[0];
  if (scan.resolution != null) return [scan.resolution, scan.formats];
  if (matching.length) {
    const key = frameKey(format, frameSize);
    const bits = bitsPerChannel(scan.bit_depth);
    return matching.reduce((a, b) =>
      (sizeFromSpec(b[0], key, b[1].includes("35mm"), scan.file_type ?? null, bits)[0] ?? 0) <
      (sizeFromSpec(a[0], key, a[1].includes("35mm"), scan.file_type ?? null, bits)[0] ?? 0)
        ? b
        : a,
    );
  }
  return [null, scan.formats];
}

export function resolutionFor(
  scan: RollScan,
  format: string,
  frameSize: string | null = null,
): ScanResolution {
  // Never null: an option with no size information comes back with
  // confidence "unknown" (and whatever depth the file type gives).
  const [spec, scope] = specFor(scan, format, frameSize);
  return deriveResolution(spec, format, scope, scan.file_type ?? null, scan.bit_depth, frameSize);
}

export function rollScansFor(lab: Lab, format: string, process: Process): RollScan[] {
  return lab.roll_scans.filter(
    (s) =>
      s.billing === "per_roll" &&
      !s.ended &&
      s.formats.includes(format as RollFormat) &&
      s.processes.includes(process),
  );
}

/** Current reading for one frame size, cheapest across variants; null
 * frame size = "any". Mirrors Python's scan_reading_for. */
export function scanReadingFor(
  scan: RollScan,
  frameSize: string | null = null,
  format: string | null = null,
  process: Process | null = null,
): PriceReading | null {
  const readings = scanReadingsFor(scan, frameSize, format, process);
  return readings.length ? readings.reduce((a, b) => (a.amount <= b.amount ? a : b)) : null;
}

/** Current readings for one frame size; null frame size = "any" (all variants).
 * Variants that narrow `formats` or `processes` are skipped unless they
 * cover the given format and process. */
export function scanReadingsFor(
  scan: RollScan,
  frameSize: string | null = null,
  format: string | null = null,
  process: Process | null = null,
): PriceReading[] {
  if (scan.price && scan.price.length) return [currentPrice(scan.price)];
  return (scan.variants ?? [])
    .filter(
      (v) =>
        (format === null || v.formats == null || v.formats.includes(format as RollFormat)) &&
        (process === null || v.processes == null || v.processes.includes(process)) &&
        (frameSize === null ||
          v.frame_sizes.includes(frameSize as FrameSizeValue) ||
          v.frame_sizes.includes("all")),
    )
    .map((v) => currentPrice(v.price));
}

/** Current price for one frame size; null frame size = "any" (cheapest variant). */
export function scanPriceFor(scan: RollScan, frameSize: string | null = null): number | null {
  const readings = scanReadingsFor(scan, frameSize);
  return readings.length ? Math.min(...readings.map((r) => r.amount)) : null;
}

/** (min, max) current price across variants, for "$15–22" display. */
export function scanPriceRange(scan: RollScan): [number, number] | null {
  if (scan.price && scan.price.length) {
    const value = currentPrice(scan.price).amount;
    return [value, value];
  }
  const values = (scan.variants ?? []).map((v) => currentPrice(v.price).amount);
  return values.length ? [Math.min(...values), Math.max(...values)] : null;
}

/** Current price per megapixel (plan 6.5); the lower reading of a range.
 * None when the size is unknown. Replaces price per MB (plan 6.5.2). */
export function pricePerMp(price: number, resolution: ScanResolution | null): number | null {
  if (!resolution || resolution.mp == null || resolution.mp <= 0) return null;
  return price / resolution.mp;
}

/** The measures as the site shows them (plan 2.2): "Prints to 11×14 ·
 * 13.9 MP", "≈ Prints to 11×14", a range "Prints to 8×10–11×14",
 * "Online only", "Below online size", or null when the size is
 * unknown. */
export function resolutionLabel(res: ScanResolution): string | null {
  if (res.print_size == null && res.online == null) return null;
  let print: string;
  if (res.print_size != null) {
    const low = `Prints to ${printLabel(res.print_size)}`;
    print =
      res.confidence === "estimated"
        ? `≈ ${low}`
        : res.print_size_high != null
          ? `${low}–${printLabel(res.print_size_high)}`
          : low;
  } else {
    print = res.online ? "Online only" : "Below online size";
  }
  if (res.confidence === "estimated" || res.confidence === "range") return print;
  const mp = res.mp != null ? res.mp.toFixed(1).replace(/\.0$/, "") : null;
  return mp ? `${print} · ${mp} MP` : print;
}

/** The resolution spec for a job: a matching variant's spec replaces the
 * option's (plan 6.2). Without a frame size, the option's spec wins,
 * else the variant reading with the smallest MP (never overstates). */
export function resolutionSpecFor(
  scan: RollScan,
  format: string,
  frameSize: string | null = null,
): ResolutionSpec | null {
  return specFor(scan, format, frameSize)[0];
}

/** The measures marker as the site shows it (plan 2.2): the marker
 * text, the ⓘ conversion ("Lab lists: … → MP"), and the matching guide
 * page. Every measure marker on the site links to the guide. */
export function classMarker(
  scan: RollScan,
  format: string,
  frameSize: string | null = null,
): { text: string | null; title: string | null; href: string } {
  const res = resolutionFor(scan, format, frameSize);
  const spec = resolutionSpecFor(scan, format, frameSize);
  const conversion = conversionText(spec, res);
  const title =
    conversion ??
    res.depth_warning ??
    (res.online == null ? "Size not published: the lab gives no measurable size" : null);
  return { text: resolutionLabel(res), title, href: guideHref(res.rule) };
}

/** What the lab publishes, in its own units (plan 6.2). */
export function publishedText(spec: ResolutionSpec | null | undefined): string | null {
  if (!spec) return null;
  if (spec.pixels) return `${spec.pixels[0]}×${spec.pixels[1]} px`;
  if (spec.megapixels != null) return `${spec.megapixels} MP`;
  if (spec.short_side_px != null) return `${spec.short_side_px} px short side`;
  if (spec.long_side_px != null) return `${spec.long_side_px} px long side`;
  if (spec.dpi != null) return `${spec.dpi} DPI`;
  if (spec.file_size_mb != null) return `${spec.file_size_mb} MB`;
  return spec.not_published ?? null;
}

/** The ⓘ conversion shown with every measure marker (plan 2.2):
 * "Lab lists: 2400 DPI → 7.7 MP". */
export function conversionText(
  spec: ResolutionSpec | null | undefined,
  res: ScanResolution,
): string | null {
  const listed = publishedText(spec);
  if (!listed || res.online == null) return null;
  const mp = res.mp != null ? res.mp.toFixed(1).replace(/\.0$/, "") : null;
  return `Lab lists: ${listed} → ${mp ?? "?"} MP`;
}

/** The scan guide page matching the rule used (plan 2.2: every size
 * class marker links to the matching page). */
export function guideHref(rule: string | null): string {
  if (rule === "S6" || rule === "S7") return "/guides/scans/file-size";
  if (rule?.startsWith("D")) return "/guides/scans/bit-depth";
  return "/guides/scans/how-labs-list-sizes";
}

// --- Resolution calculator (plan 2.3) ----------------------------------------

// Standard print sizes in inches, smallest first (plan 2.3 outputs).
export const PRINT_SIZES_IN: [number, number][] = [
  [4, 6],
  [5, 7],
  [8, 10],
  [11, 14],
  [16, 20],
  [20, 24],
  [24, 36],
];

/** Print size label ("4×6"). */
export function printLabel(size: [number, number]): string {
  return `${size[0]}×${size[1]}`;
}

/** Ordering of the standard print sizes, for "prints up to" filtering
 * and the "biggest scan" ordering (plan 2.1, 6.5). */
export const PRINT_ORDER: Map<string, number> = new Map(
  PRINT_SIZES_IN.map((size, i) => [printLabel(size), i]),
);

export function printAtDpi(pixels: [number, number], dpi: number): [number, number] {
  return [pixels[0] / dpi, pixels[1] / dpi];
}

/** Largest standard print size that fits, orientation-insensitive; a
 * 0.1 inch tolerance absorbs rounding at common resolutions. */
export function largestStandardPrint(pixels: [number, number], dpi: number): [number, number] | null {
  const [w, h] = printAtDpi(pixels, dpi);
  const lo = Math.min(w, h);
  const hi = Math.max(w, h);
  let best: [number, number] | null = null;
  for (const size of PRINT_SIZES_IN) {
    const short = Math.min(...size);
    const long = Math.max(...size);
    if (short <= lo + 0.1 && long <= hi + 0.1) best = size;
  }
  return best;
}

export type { CalculatorReport, PrintAtDpi } from "./types";
import type { CalculatorReport, PrintAtDpi } from "./types";

/** Everything the scan guide's calculator shows for one input set
 * (plan 2.3); the same S/D rules that classify lab scans, so the guide
 * and the site cannot disagree. Mirrors calculator_report in Python. */
export function calculatorReport(
  spec: ResolutionSpec,
  bitDepth: number | null,
  fileType: string | null,
  format: string,
  frameSize: string | null = null,
): CalculatorReport {
  const resolution = deriveResolution(spec, format, [format], fileType, bitDepth, frameSize);
  const report: CalculatorReport = {
    megapixels: resolution.mp,
    megapixels_high: resolution.mp_high,
    confidence: resolution.confidence,
    rule: resolution.rule,
    online: resolution.online,
    largest_print: resolution.print_size,
    largest_print_high: resolution.print_size_high,
    effective_dpi:
      resolution.effective_dpi != null
        ? Math.round(resolution.effective_dpi * 10) / 10
        : null,
    detail: resolution.detail,
    depth: resolution.depth,
    depth_level: resolution.depth_level,
    depth_warning: resolution.depth_warning,
    pixels: resolution.pixels,
  };
  if (resolution.pixels != null) {
    const px = resolution.pixels;
    const toPrint = (dpi: 300 | 200): PrintAtDpi => {
      const [w, h] = printAtDpi(px, dpi);
      return { inches: [Math.round(w * 10) / 10, Math.round(h * 10) / 10], standard: largestStandardPrint(px, dpi) };
    };
    report.print_300dpi = toPrint(300);
    report.print_200dpi = toPrint(200);
  }
  return report;
}

export function devPriceFor(lab: Lab, format: string, process: string): Developing | undefined {
  return lab.developing.find(
    (d) => !d.ended && d.format === format && d.process === process,
  );
}

/** Newest price reading date anywhere in the lab file (plan 6.5). */
export function lastVerified(lab: Lab): string | null {
  let newest: string | null = null;
  const visit = (readings: PriceReading[] | null | undefined) => {
    for (const r of readings ?? []) {
      if (!newest || r.date > newest) newest = r.date;
    }
  };
  lab.developing.forEach((d) => visit(d.price));
  lab.roll_scans.forEach((s) => {
    visit(s.price);
    (s.variants ?? []).forEach((v) => visit(v.price));
    (s.add_ons ?? []).forEach((a) => visit(a.price));
  });
  lab.specialty_scans.forEach((s) => s.variants.forEach((v) => visit(v.price)));
  if (lab.sheet_film?.price_per_sheet) visit(lab.sheet_film.price_per_sheet);
  return newest;
}

/** Price change of the newest reading vs the previous one, with dates. */
export function priceChangeInfo(
  readings: { amount: number; date: string }[],
): { change: number; since: string } | null {
  if (readings.length < 2) return null;
  const change = readings[0].amount - readings[1].amount;
  return change === 0 ? null : { change, since: readings[1].date };
}

// --- Standard quotes (plan 6.5.1) ---------------------------------------------
//
// A standard quote prices one job at one lab the same way for every lab,
// whatever shape the lab's menu is. It is the only input to the finder,
// the price grid and the compare page. Ported from src/filmlabs/derive.py;
// the vitest parity test checks this file against the Python reference's
// output over every lab and job.

export type QuotePath = "dev_only" | "bundle" | "separate" | "unknown";

export interface Quote {
  path: QuotePath;
  total: number | null; // null only for unknown includes_dev without a dev price
  devPart: number | null; // published dev price, or the bundle's implied one
  scanPart: number | null; // published scan price, or implied (bundle minus dev)
  implied: boolean; // scanPart is calculated, not published
  kind: PriceKind; // "from" when any contributing reading is a minimum
  devUnknown: boolean; // includes_dev: unknown; total "may exclude developing"
  otherTotal: number | null; // the pricier path at the same level, when both exist
  option: RollScan | null; // null for dev_only
  resolution: ScanResolution | null;
  date: string | null; // newest contributing reading date
  turnaround: string | null; // the developing entry's turnaround for the job
}

function optionQuote(
  scan: RollScan,
  format: string,
  process: Process,
  frameSize: string | null,
  resolution: ScanResolution | null,
  devReading: PriceReading | null,
  turnaround: string | null,
): Quote | null {
  const reading = scanReadingFor(scan, frameSize, format, process);
  if (!reading) return null;
  const devAmount = devReading?.amount ?? null;
  const devFrom = devReading != null && devReading.kind === "from";
  const kind: PriceKind = devFrom || reading.kind === "from" ? "from" : "exact";
  const date =
    devReading && devReading.date > reading.date ? devReading.date : reading.date;
  if (scan.includes_dev === true) {
    if (devAmount != null) {
      return {
        path: "bundle",
        total: reading.amount,
        devPart: devAmount,
        scanPart: reading.amount - devAmount,
        implied: true,
        kind,
        devUnknown: false,
        otherTotal: null,
        option: scan,
        resolution,
        date,
        turnaround,
      };
    }
    // bundle $18.90 · dev not sold separately
    return {
      path: "bundle",
      total: reading.amount,
      devPart: null,
      scanPart: null,
      implied: false,
      kind: reading.kind,
      devUnknown: false,
      otherTotal: null,
      option: scan,
      resolution,
      date,
      turnaround,
    };
  }
  if (scan.includes_dev === false) {
    if (devAmount == null) return null; // sold separately but the lab has no dev price
    return {
      path: "separate",
      total: devAmount + reading.amount,
      devPart: devAmount,
      scanPart: reading.amount,
      implied: false,
      kind,
      devUnknown: false,
      otherTotal: null,
      option: scan,
      resolution,
      date,
      turnaround,
    };
  }
  // includes_dev unknown: developing + option price, marked (plan 2.2).
  return {
    path: "unknown",
    total: devAmount != null ? devAmount + reading.amount : null,
    devPart: devAmount,
    scanPart: reading.amount,
    implied: false,
    kind,
    devUnknown: true,
    otherTotal: null,
    option: scan,
    resolution,
    date,
    turnaround,
  };
}

/** The quote for one scan option under one purchase path (plan 6.5.1);
 * null when the scan is sold separately and the lab has no developing
 * price (the lab page still shows the option, with "—"). */
export function optionQuoteFor(
  lab: Lab,
  scan: RollScan,
  format: string,
  process: Process,
  frameSize: string | null = null,
): Quote | null {
  const dev = devPriceFor(lab, format, process);
  const devReading = dev?.price.length ? currentPrice(dev.price) : null;
  const turnaround = dev?.turnaround ?? null;
  const resolution = resolutionFor(scan, format, frameSize);
  return optionQuote(scan, format, process, frameSize, resolution, devReading, turnaround);
}

/** One quote per per-roll scan option that can do the job. */
export function scanCandidates(
  lab: Lab,
  format: string,
  process: Process,
  frameSize: string | null = null,
): Quote[] {
  const dev = devPriceFor(lab, format, process);
  const devReading = dev?.price.length ? currentPrice(dev.price) : null;
  const turnaround = dev?.turnaround ?? null;
  const candidates: Quote[] = [];
  for (const scan of rollScansFor(lab, format, process)) {
    const resolution = resolutionFor(scan, format, frameSize);
    const quote = optionQuote(
      scan,
      format,
      process,
      frameSize,
      resolution,
      devReading,
      turnaround,
    );
    if (quote) candidates.push(quote);
  }
  return candidates;
}

// Scan uses (plan 2.1, 6.5.1): what the scan is for. "prints-<w>x<h>"
// (one per PRINT_SIZES_IN) selects scans that fill that print at 300 DPI.
export const SCAN_USES = ["online", "cheapest", "full-detail", "biggest"] as const;
export const PRINT_USES = PRINT_SIZES_IN.map(([w, h]) => `prints-${w}x${h}`) as string[];
export const ALL_SCAN_USES = [...SCAN_USES, ...PRINT_USES];

/** Concrete 120 frame sizes; "all" in a variant expands to these (plan 6.2). */
export const CONCRETE_FRAME_SIZES = ["645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17"] as const;

/** Whether a scan quote qualifies for a use (plan 6.5.1); exported for
 * the finder's 120 detail grouping (plan 2.1). */
export function qualifiesForUse(quote: Quote, use: string): boolean {
  return qualifies(quote, use);
}

/** The quote for a use among scans that also reach a detail level
 * (plan 2.1's 120 grouping): the finder's "Keeps 120's extra detail"
 * group shows each lab's cheapest scan that fills the print *and* is at
 * least "Beyond 35mm" (rank >= 1). Mirrors quote_for_use in Python. */
export function quoteForUse(
  lab: Lab,
  format: string,
  process: Process,
  frameSize: string | null,
  use: string,
  minDetailRank = 0,
): Quote | null {
  const candidates = scanCandidates(lab, format, process, frameSize).filter(
    (q) =>
      qualifies(q, use) &&
      q.resolution?.detail != null &&
      DETAIL_RANK[q.resolution.detail] >= minDetailRank,
  );
  return bestQuote(candidates, use === "biggest");
}

/** Whether a scan quote qualifies for a use (plan 6.5.1): by its 6.5.3
 * measures, lower reading. Every scan qualifies for *cheapest, any
 * size*; options with no size qualify for no other use. */
function qualifies(quote: Quote, use: string): boolean {
  const res = quote.resolution;
  if (use === "cheapest") return true;
  if (res == null || res.mp == null) return false;
  if (use === "online") return res.online === true;
  if (use === "full-detail") return res.detail === DETAIL_FULL;
  if (use === "biggest") return true; // every sized option is in the running
  if (use.startsWith("prints-")) {
    const [w, h] = use.slice("prints-".length).split("x").map(Number);
    return (
      res.print_size != null &&
      PRINT_ORDER.get(printLabel(res.print_size))! >= PRINT_ORDER.get(`${w}×${h}`)!
    );
  }
  throw new Error(`unknown scan use ${use}`);
}

/** The "biggest scan" ordering (plan 6.5): largest print (lower
 * reading), then the higher detail level, then the larger megapixels,
 * then the higher depth level; lowest total breaks ties. */
function biggestKey(q: Quote): (number | string)[] {
  const res = q.resolution;
  if (res == null || res.print_size == null) {
    // Unsized options rank below every sized one (min semantics:
    // smaller key wins, so unsized must be the LARGEST key).
    return [1e9, 1e9, 0, -1, q.total ?? 0, q.option?.label ?? ""];
  }
  return [
    -PRINT_ORDER.get(printLabel(res.print_size))!,
    -(res.detail ? DETAIL_RANK[res.detail] : -1),
    -(res.mp ?? 0),
    -(res.depth_level ?? -1),
    q.total ?? Number.POSITIVE_INFINITY,
    q.option?.label ?? "",
  ];
}

/** The quote a use returns: the cheapest qualifying purchase path,
 * except *biggest*, which takes the 6.5 ordering. When both a bundle
 * and a separate path exist, the cheaper one wins and `otherTotal`
 * keeps the other's total (plan 2.2). */
function bestQuote(pool: Quote[], biggest = false): Quote | null {
  const priced = pool.filter((q) => q.total != null);
  if (!priced.length) return pool[0] ?? null; // unknown dev, no total
  const best = biggest
    ? priced.reduce((a, b) => (cmpArrays(biggestKey(b), biggestKey(a)) < 0 ? b : a))
    : priced.reduce((a, b) => (cmpQuote(b, a) < 0 ? b : a));
  const others = priced.filter((q) => q.path !== best.path);
  return {
    ...best,
    otherTotal: others.length ? Math.min(...others.map((q) => q.total!)) : null,
  };
}

function cmpArrays(a: (number | string)[], b: (number | string)[]): number {
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return a[i]! < b[i]! ? -1 : 1;
  }
  return 0;
}

/** The quote for every scan use of a job (plan 6.5.1). Keys: "dev_only"
 * plus the uses of ALL_SCAN_USES. */
export function standardQuotes(
  lab: Lab,
  format: string,
  process: Process,
  frameSize: string | null = null,
): Record<string, Quote | null> {
  const quotes: Record<string, Quote | null> = { dev_only: null };
  for (const use of ALL_SCAN_USES) quotes[use] = null;
  const dev = devPriceFor(lab, format, process);
  const devReading = dev?.price.length ? currentPrice(dev.price) : null;
  if (devReading) {
    quotes.dev_only = {
      path: "dev_only",
      total: devReading.amount,
      devPart: devReading.amount,
      scanPart: null,
      implied: false,
      kind: devReading.kind,
      devUnknown: false,
      otherTotal: null,
      option: null,
      resolution: null,
      date: devReading.date,
      turnaround: dev?.turnaround ?? null,
    };
  }
  const candidates = scanCandidates(lab, format, process, frameSize);
  for (const use of ALL_SCAN_USES) {
    quotes[use] = bestQuote(candidates.filter((q) => qualifies(q, use)), use === "biggest");
  }
  return quotes;
}

/** Cheapest wins; label breaks exact ties (matches the Python reference). */
function cmpQuote(a: Quote, b: Quote): number {
  return a.total! - b.total! || (a.option?.label ?? "").localeCompare(b.option?.label ?? "");
}

// --- Job matching (plan 2.1) -------------------------------------------------

export type ScanChoice =
  | "none"
  | "online"
  | "cheapest"
  | "full-detail"
  | "biggest"
  | `prints-${string}`;

export interface Job {
  format: RollFormat;
  frameSize: string | null; // 120 only
  process: Process;
  scan: ScanChoice;
}

export interface ScanMatch {
  scan: RollScan;
  price: number | null; // published or implied scan part of the total
  kind: PriceKind;
  resolution: ScanResolution | null;
  path: QuotePath;
  devPart: number | null;
  scanPart: number | null;
  implied: boolean;
  otherTotal: number | null;
}

export interface JobMatch {
  lab: Lab;
  canDo: boolean;
  total: number | null; // null when it cannot be computed
  kind: PriceKind;
  devUnknown: boolean; // "may exclude developing" warning
  dev: number | null;
  devKind: PriceKind;
  scan: ScanMatch | null;
  turnaround: string | null;
}

export function matchJob(lab: Lab, job: Job, minDetailRank = 0): JobMatch {
  const quotes = standardQuotes(lab, job.format, job.process, job.frameSize);
  const devQuote = quotes.dev_only;
  const dev = devQuote?.total ?? null;
  const devKind: PriceKind = devQuote?.kind ?? "exact";
  const turnaround = devQuote?.turnaround ?? null;

  const noMatch = (): JobMatch => ({
    lab,
    canDo: false,
    total: null,
    kind: "exact",
    devUnknown: false,
    dev,
    devKind,
    scan: null,
    turnaround,
  });

  if (job.scan === "none") {
    if (!devQuote) return noMatch();
    return {
      lab,
      canDo: true,
      total: devQuote.total,
      kind: devQuote.kind,
      devUnknown: false,
      dev,
      devKind,
      scan: null,
      turnaround,
    };
  }

  // The use's quote; biggest has already taken the 6.5 ordering. With
  // minDetailRank, only scans at that detail level qualify (plan 2.1's
  // 120 grouping).
  const quote =
    minDetailRank === 0
      ? quotes[job.scan]
      : quoteForUse(lab, job.format, job.process, job.frameSize, job.scan, minDetailRank);
  if (!quote) return noMatch();
  if (quote.total == null) {
    // Only unknown-dev options with no dev price: can do it, no total.
    return {
      lab,
      canDo: true,
      total: null,
      kind: "exact",
      devUnknown: true,
      dev,
      devKind,
      scan: toScanMatch(quote),
      turnaround,
    };
  }
  return {
    lab,
    canDo: true,
    total: quote.total,
    kind: quote.kind,
    devUnknown: quote.devUnknown,
    dev,
    devKind,
    scan: toScanMatch(quote),
    turnaround,
  };
}

function toScanMatch(q: Quote): ScanMatch {
  return {
    scan: q.option!,
    price: q.scanPart,
    kind: q.kind,
    resolution: q.resolution,
    path: q.path,
    devPart: q.devPart,
    scanPart: q.scanPart,
    implied: q.implied,
    otherTotal: q.otherTotal,
  };
}

/** Specialty capabilities as filter chips (plan 2.1). */
export function hasSpecialty(lab: Lab, chip: string, equipment: Map<string, string>): boolean {
  // Categories of this lab's scan equipment plus its specialty scan types.
  const categories = new Set(
    lab.specialty_scans
      .map((s) => (s.scanner ? equipment.get(s.scanner) : undefined))
      .filter((c): c is string => c != null),
  );
  const types = new Set(lab.specialty_scans.map((s) => s.type));
  switch (chip) {
    case "drum":
      return types.has("drum") || categories.has("drum");
    case "virtual-drum":
      return types.has("virtual-drum") || categories.has("virtual-drum");
    case "flatbed":
      return types.has("flatbed") || categories.has("flatbed");
    case "rental":
      return types.has("rental");
    case "sheet":
      return !!lab.sheet_film?.develops?.length;
    default:
      return false;
  }
}

/** Full detail via a specialty scan (plan 2.1): the lab's cheapest
 * per-frame specialty scan that reaches Full detail for the job's
 * format and frame (without one, 6x6 is assumed, as everywhere). The
 * per-frame price keeps it outside the per-roll comparison; the finder
 * flags these labs below the results instead. Null when none qualifies
 * — most specialty scans publish no size. */
export function specialtyFullDetail(
  lab: Lab,
  format: string,
  frameSize: string | null,
): { label: string; price: number; kind: PriceKind } | null {
  let best: { label: string; price: number; kind: PriceKind } | null = null;
  for (const special of lab.specialty_scans) {
    if (special.ended || special.billing !== "per_frame" || special.resolution == null) continue;
    const res = deriveResolution(special.resolution, format, [], null, null, frameSize);
    if (res.detail !== DETAIL_FULL) continue;
    for (const v of special.variants) {
      if (v.formats != null && !v.formats.includes(format as FilmFormat)) continue;
      const reading = v.price?.length ? currentPrice(v.price) : null;
      if (reading == null) continue;
      if (best == null || reading.amount < best.price) {
        best = { label: special.label, price: reading.amount, kind: reading.kind };
      }
    }
  }
  return best;
}

// --- Static job pages (plan 2.6) ---------------------------------------------
//
// /prices/<format>-<process>[-<frame>]/<use>: one static page per job and
// use, for search engines and agents. Uses: develop only, cheapest scan
// (any size), posting online (the default, the bare job path), prints
// 8x10 / 11x14 / 16x20 and full detail.

export const JOB_PAGE_USES = [
  "develop-only",
  "cheapest",
  "online",
  "prints-8x10",
  "prints-11x14",
  "prints-16x20",
  "full-detail",
] as const;

export type JobPageUse = (typeof JOB_PAGE_USES)[number];

const JOB_PAGE_USE_TO_SCAN: Record<JobPageUse, ScanChoice> = {
  "develop-only": "none",
  cheapest: "cheapest",
  online: "online",
  "prints-8x10": "prints-8x10",
  "prints-11x14": "prints-11x14",
  "prints-16x20": "prints-16x20",
  "full-detail": "full-detail",
};

export function jobPageUseToScan(use: JobPageUse): ScanChoice {
  return JOB_PAGE_USE_TO_SCAN[use];
}

const JOB_PAGE_FRAMES = ["645", "6x6", "6x7", "6x9"] as const;

/** Every static job page path (plan 2.6): the bare job path is *posting
 * online*, the default use. */
export function jobPagePaths(): string[] {
  const paths: string[] = [];
  for (const format of ["35mm", "120"] as const) {
    for (const process of ["c41", "bw", "e6"] as const) {
      const base = `${format}-${process}`;
      const jobs =
        format === "120" ? [base, ...JOB_PAGE_FRAMES.map((f) => `${base}-${f}`)] : [base];
      for (const job of jobs) {
        paths.push(`/prices/${job}`);
        for (const use of JOB_PAGE_USES) {
          if (use === "online") continue; // the bare job path
          paths.push(`/prices/${job}/${use}`);
        }
      }
    }
  }
  return paths;
}

/** A job page path split into its job and use ("online" for the bare
 * path); null when the path is not a job page. */
export function parseJobPagePath(
  path: string,
): { format: RollFormat; process: Process; frameSize: string | null; use: JobPageUse } | null {
  const parts = path.split("/").filter(Boolean); // ["prices", job, use?]
  if (parts[0] !== "prices" || parts.length < 2 || parts.length > 3) return null;
  const segments = parts[1].split("-");
  const format = segments[0] as RollFormat;
  const process = segments[1] as Process;
  if ((format !== "35mm" && format !== "120") || !["c41", "bw", "e6"].includes(process)) {
    return null;
  }
  const frameSize = format === "120" && segments.length === 3 ? segments[2] : null;
  const use = (parts[2] ?? "online") as JobPageUse;
  if (!(JOB_PAGE_USES as readonly string[]).includes(use)) return null;
  if (format === "35mm" && segments.length !== 2) return null;
  if (format === "120" && segments.length !== 2 && segments.length !== 3) return null;
  return { format, process, frameSize, use };
}

/** The finder's 120 detail grouping (plan 2.1), shared with the static
 * job pages: labs split into those whose cheapest scan that does the job
 * also keeps at least "Beyond 35mm" detail, the rest that can do the
 * job, and labs whose scans all have unknown size. Sorted by total. */
export interface JobGroups {
  keeps: JobMatch[];
  less: JobMatch[];
  plain: JobMatch[];
  unsized: JobMatch[];
}

export function groupByDetail(labs: Lab[], job: Job): JobGroups {
  const is120DetailJob =
    job.format === "120" &&
    job.scan !== "none" &&
    job.scan !== "cheapest" &&
    (job.scan.startsWith("prints-") || job.scan === "biggest");
  const byTotal = (a: JobMatch, b: JobMatch) =>
    (a.total ?? Number.POSITIVE_INFINITY) - (b.total ?? Number.POSITIVE_INFINITY) ||
    a.lab.name.localeCompare(b.lab.name);
  const groups: JobGroups = { keeps: [], less: [], plain: [], unsized: [] };
  for (const lab of labs) {
    const match = matchJob(lab, job);
    if (match.canDo) {
      if (is120DetailJob) {
        const strict = matchJob(lab, job, 1);
        if (strict.canDo) groups.keeps.push(strict);
        else groups.less.push(match);
      } else {
        groups.plain.push(match);
      }
      continue;
    }
    if (job.scan !== "none" && job.scan !== "cheapest") {
      const candidates = scanCandidates(lab, job.format, job.process, job.frameSize);
      if (candidates.length && candidates.every((q) => q.resolution?.mp == null)) {
        groups.unsized.push(matchJob(lab, { ...job, scan: "cheapest" }));
      }
    }
  }
  groups.keeps.sort(byTotal);
  groups.less.sort(byTotal);
  groups.plain.sort(byTotal);
  groups.unsized.sort(byTotal);
  return groups;
}
