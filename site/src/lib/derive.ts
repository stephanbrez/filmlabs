// Calculated values, ported from src/filmlabs/derive.py (plan 6.5).
// Both sides implement the same rules; the Python side is the tested
// reference, the Python tests in tests/unit/test_derive.py pin the
// behaviour this file must match.
import type {
  Developing,
  Lab,
  PriceKind,
  PriceReading,
  Process,
  ResolutionSpec,
  RollFormat,
  RollScan,
  ScanVariant,
  SizeClass,
} from "./types";

type FrameSizeValue = ScanVariant["frame_sizes"][number];

// Upper bounds of S, M, L per format (plan 6.5).
const CLASS_BOUNDS: Record<RollFormat, [number, number, number]> = {
  "35mm": [4, 12, 30],
  "120": [8, 25, 60],
};

export const CLASS_RANK: Record<SizeClass, number> = { S: 0, M: 1, L: 2, XL: 3 };

export const SIZE_CLASSES: SizeClass[] = ["S", "M", "L", "XL"];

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

export function sizeClass(mp: number, format: string): SizeClass | null {
  const bounds = CLASS_BOUNDS[format as RollFormat];
  if (!bounds) return null;
  if (mp < bounds[0]) return "S";
  if (mp < bounds[1]) return "M";
  if (mp < bounds[2]) return "L";
  return "XL";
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
  size_class: SizeClass | null; // class of the lower reading
  size_class_high: SizeClass | null; // class of the upper reading, ranges only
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
  const [mpLow, mpHigh, confidence, rule, pixels] = sizeFromSpec(
    spec ?? { not_published: "n/a" },
    frameKey(format, frameSize),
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
  return {
    mp: mpLow,
    mp_high: mpHigh,
    confidence: effConfidence,
    rule: effRule,
    depth,
    depth_level: depthLevel,
    depth_warning: depthWarning,
    pixels,
    size_class: mpLow != null ? sizeClass(mpLow, format) : null,
    size_class_high: mpHigh != null ? sizeClass(mpHigh, format) : null,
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

/** Size marker per confidence (plan 2.2): "M · 6.1 MP", "≈M", "M–L",
 * or null when the size is unknown. */
export function resolutionLabel(res: ScanResolution): string | null {
  if (res.size_class == null) return null;
  if (res.confidence === "range") {
    return res.size_class_high ? `${res.size_class}–${res.size_class_high}` : res.size_class;
  }
  if (res.confidence === "estimated") return `≈${res.size_class}`;
  const mp = res.mp != null ? res.mp.toFixed(1).replace(/\.0$/, "") : null;
  return mp ? `${res.size_class} · ${mp} MP` : res.size_class;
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

/** The size class marker as the site shows it (plan 2.2): the marker
 * text, the ⓘ conversion ("Lab lists: … → M"), and the matching guide
 * page. Every size class marker on the site links to the guide. */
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
    (res.size_class == null ? "Size not published: the lab gives no measurable size" : null);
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

/** The ⓘ conversion shown with every size class marker (plan 2.2):
 * "Lab lists: 2400 DPI → 7.7 MP → M". */
export function conversionText(spec: ResolutionSpec | null | undefined, res: ScanResolution): string | null {
  const listed = publishedText(spec);
  if (!listed || res.size_class == null) return null;
  const mp = res.mp != null ? res.mp.toFixed(1).replace(/\.0$/, "") : null;
  const cls =
    res.confidence === "estimated"
      ? `≈${res.size_class}`
      : res.size_class_high
        ? `${res.size_class}–${res.size_class_high}`
        : res.size_class;
  return `Lab lists: ${listed} → ${mp ?? "?"} MP → ${cls}`;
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
    size_class: resolution.size_class,
    size_class_high: resolution.size_class_high,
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
  return lab.developing.find((d) => d.format === format && d.process === process);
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

export const QUOTE_LEVELS = ["S", "M", "L", "XL", "unknown"] as const;

/** Concrete 120 frame sizes; "all" in a variant expands to these (plan 6.2). */
export const CONCRETE_FRAME_SIZES = ["645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17"] as const;

/** The quote for every scan level of a job (plan 6.5.1). The quote for a
 * level is the cheapest purchase path among the options at that level;
 * when both a bundle and a separate path exist, the cheaper one wins and
 * `otherTotal` keeps the other's total (plan 2.2). */
export function standardQuotes(
  lab: Lab,
  format: string,
  process: Process,
  frameSize: string | null = null,
): Record<string, Quote | null> {
  const quotes: Record<string, Quote | null> = { dev_only: null };
  for (const level of QUOTE_LEVELS) quotes[level] = null;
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
  const byLevel: Record<string, Quote[]> = {};
  for (const level of QUOTE_LEVELS) byLevel[level] = [];
  for (const quote of scanCandidates(lab, format, process, frameSize)) {
    const level = quote.resolution?.size_class ?? "unknown";
    byLevel[level].push(quote);
  }
  for (const level of QUOTE_LEVELS) {
    const priced = byLevel[level].filter((q) => q.total != null);
    if (!priced.length) {
      quotes[level] = byLevel[level][0] ?? null; // unknown dev, no total
      continue;
    }
    const best = priced.reduce((a, b) => (cmpQuote(b, a) < 0 ? b : a));
    const others = priced.filter((q) => q.path !== best.path);
    quotes[level] = {
      ...best,
      otherTotal: others.length ? Math.min(...others.map((q) => q.total!)) : null,
    };
  }
  return quotes;
}

/** Cheapest wins; label breaks exact ties (matches the Python reference). */
function cmpQuote(a: Quote, b: Quote): number {
  return a.total! - b.total! || (a.option?.label ?? "").localeCompare(b.option?.label ?? "");
}

// --- Job matching (plan 2.1) -------------------------------------------------

export type ScanChoice = "none" | "cheapest" | "best" | `>=${SizeClass}`;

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

export function matchJob(lab: Lab, job: Job): JobMatch {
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

  const candidates = scanCandidates(lab, job.format, job.process, job.frameSize);
  let pool: Quote[];
  if (job.scan === "cheapest") {
    pool = candidates;
  } else if (job.scan.startsWith(">=")) {
    const minRank = CLASS_RANK[job.scan.slice(2) as SizeClass];
    pool = candidates.filter(
      (q) =>
        q.resolution?.size_class != null && CLASS_RANK[q.resolution.size_class] >= minRank,
    );
  } else {
    // best: the highest size class the lab offers (lower reading), then
    // the larger megapixels, then the higher depth level; price only
    // breaks ties (plan 2.1, 6.5). Options with no size information are
    // never best if a sized option exists.
    const sized = candidates.filter((q) => q.resolution?.size_class != null);
    if (sized.length) {
      const top = Math.max(...sized.map((q) => CLASS_RANK[q.resolution!.size_class!]));
      const topPool = sized.filter((q) => CLASS_RANK[q.resolution!.size_class!] === top);
      const largest = Math.max(...topPool.map((q) => q.resolution!.mp ?? 0));
      const withMp = topPool.filter((q) => (q.resolution!.mp ?? 0) === largest);
      const deepest = Math.max(...withMp.map((q) => q.resolution!.depth_level ?? -1));
      pool = withMp.filter((q) => (q.resolution!.depth_level ?? -1) === deepest);
    } else {
      pool = candidates;
    }
  }
  if (!pool.length) return noMatch();
  const priced = pool.filter((q) => q.total != null);
  if (!priced.length) {
    // Only unknown-dev options with no dev price: can do it, no total.
    return {
      lab,
      canDo: true,
      total: null,
      kind: "exact",
      devUnknown: true,
      dev,
      devKind,
      scan: toScanMatch(pool[0]),
      turnaround,
    };
  }
  const best = priced.reduce((a, b) => (cmpQuote(b, a) < 0 ? b : a));
  return {
    lab,
    canDo: true,
    total: best.total,
    kind: best.kind,
    devUnknown: best.devUnknown,
    dev,
    devKind,
    scan: toScanMatch(best),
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
