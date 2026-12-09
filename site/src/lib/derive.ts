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

export function megapixels(
  pixels: [number, number] | null | undefined,
  fileSizeMb: number | null | undefined,
  bitDepth: number | null | undefined,
  fileType: string | null | undefined,
): { mp: number; estimated: boolean } | null {
  if (pixels) return { mp: (pixels[0] * pixels[1]) / 1_000_000, estimated: false };
  if (fileSizeMb == null) return null;
  if (bitDepth != null) return { mp: (fileSizeMb * 8) / bitDepth, estimated: false };
  const depth = fileType === "tiff" ? 48 : 24;
  return { mp: (fileSizeMb * 8) / depth, estimated: true };
}

export function sizeClass(mp: number, format: string): SizeClass | null {
  const bounds = CLASS_BOUNDS[format as RollFormat];
  if (!bounds) return null;
  if (mp < bounds[0]) return "S";
  if (mp < bounds[1]) return "M";
  if (mp < bounds[2]) return "L";
  return "XL";
}

export interface ScanResolution {
  mp: number;
  estimated: boolean;
  pixels: [number, number] | null;
  size_class: SizeClass | null;
}

/** A variant covers the format and frame size (plan 6.2). */
function variantMatches(v: ScanVariant, format: string, frameSize: string | null): boolean {
  if (v.formats != null && !v.formats.includes(format as RollFormat)) return false;
  return frameSize === null || v.frame_sizes.includes(frameSize as FrameSizeValue) || v.frame_sizes.includes("all");
}

export function resolutionFor(
  scan: RollScan,
  format: string,
  frameSize: string | null = null,
): ScanResolution | null {
  const variantPixels = (scan.variants ?? [])
    .map((v) => v.pixels)
    .filter((p): p is [number, number] => p != null);
  // A matching variant's published pixel dimensions or file-size
  // override win when the lab publishes them per frame size (plan 6.2).
  if (frameSize != null) {
    for (const v of scan.variants ?? []) {
      if (!variantMatches(v, format, frameSize)) continue;
      if (v.pixels != null) {
        const mp = (v.pixels[0] * v.pixels[1]) / 1_000_000;
        return { mp, estimated: false, pixels: v.pixels, size_class: sizeClass(mp, format) };
      }
      if (v.file_size_mb != null) {
        const mp = megapixels(null, v.file_size_mb, scan.bit_depth, scan.file_type);
        if (mp) return { mp: mp.mp, estimated: mp.estimated, pixels: null, size_class: sizeClass(mp.mp, format) };
      }
    }
  }
  const mp = megapixels(null, scan.file_size_mb, scan.bit_depth, scan.file_type);
  const resolved =
    mp ??
    (variantPixels.length
      ? {
          mp: smallest(variantPixels).reduce((a, b) => a * b) / 1_000_000,
          estimated: false,
        }
      : null);
  if (!resolved) return null;
  return {
    mp: resolved.mp,
    estimated: resolved.estimated,
    pixels: variantPixels.length ? smallest(variantPixels) : null,
    size_class: sizeClass(resolved.mp, format),
  };
}

function smallest(pixels: [number, number][]): [number, number] {
  return pixels.reduce((a, b) => (a[0] * a[1] <= b[0] * b[1] ? a : b));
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
    // best: the highest size class the lab offers (then the larger pixel
    // count or file size); price only breaks ties (plan 2.1). Options
    // with no size information are never best if a sized option exists.
    const sized = candidates.filter((q) => q.resolution?.size_class != null);
    if (sized.length) {
      const top = Math.max(...sized.map((q) => CLASS_RANK[q.resolution!.size_class!]));
      const topPool = sized.filter((q) => CLASS_RANK[q.resolution!.size_class!] === top);
      const largest = Math.max(...topPool.map((q) => q.resolution!.mp));
      pool = topPool.filter((q) => q.resolution!.mp === largest);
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
