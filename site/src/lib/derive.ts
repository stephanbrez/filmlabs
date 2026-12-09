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

export function resolutionFor(
  scan: RollScan,
  format: string,
  frameSize: string | null = null,
): ScanResolution | null {
  const variantPixels = (scan.variants ?? [])
    .map((v) => v.pixels)
    .filter((p): p is [number, number] => p != null);
  // A variant's published pixel dimensions win when the lab publishes
  // them per frame size (plan 6.2).
  if (frameSize != null) {
    for (const v of scan.variants ?? []) {
      if (v.pixels != null && (v.frame_sizes.includes(frameSize as FrameSizeValue) || v.frame_sizes.includes("all"))) {
        const mp = (v.pixels[0] * v.pixels[1]) / 1_000_000;
        return { mp, estimated: false, pixels: v.pixels, size_class: sizeClass(mp, format) };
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

/** Current readings for one frame size; null frame size = "any" (all variants). */
export function scanReadingsFor(scan: RollScan, frameSize: string | null = null): PriceReading[] {
  if (scan.price && scan.price.length) return [currentPrice(scan.price)];
  return (scan.variants ?? [])
    .filter(
      (v) =>
        frameSize === null ||
        v.frame_sizes.includes(frameSize as FrameSizeValue) ||
        v.frame_sizes.includes("all"),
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
  price: number;
  kind: PriceKind;
  resolution: ScanResolution | null;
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
  const dev = devPriceFor(lab, job.format, job.process);
  const devReading = dev?.price.length ? currentPrice(dev.price) : null;
  const devPrice = devReading?.amount ?? null;
  const devKind: PriceKind = devReading?.kind ?? "exact";
  const turnaround = dev?.turnaround ?? null;

  const candidates = rollScansFor(lab, job.format, job.process);
  const frameSize = job.format === "120" ? job.frameSize : null;
  let chosen: RollScan | null = null;
  if (job.scan !== "none") {
    const priced = candidates
      .map((s) => ({ s, price: scanPriceFor(s, job.format === "120" ? job.frameSize : null) }))
      .filter((c): c is { s: RollScan; price: number } => c.price !== null);
    if (job.scan === "cheapest" || job.scan.startsWith(">=")) {
      const minClass = job.scan.startsWith(">=") ? (job.scan.slice(2) as SizeClass) : null;
      const eligible = minClass
        ? priced.filter((c) => {
            const res = resolutionFor(c.s, job.format, frameSize);
            return res?.size_class != null && CLASS_RANK[res.size_class] >= CLASS_RANK[minClass];
          })
        : priced;
      if (!eligible.length) {
        return noMatch(lab, devPrice, devKind, turnaround);
      }
      eligible.sort((a, b) => a.price - b.price);
      chosen = eligible[0].s;
    } else {
      // best
      if (!priced.length) return noMatch(lab, devPrice, devKind, turnaround);
      priced.sort((a, b) => b.price - a.price);
      chosen = priced[0].s;
    }
  }

  let scanPrice = 0;
  if (chosen) {
    const price = scanPriceFor(chosen, frameSize);
    if (price == null) return noMatch(lab, devPrice, devKind, turnaround);
    scanPrice = price;
  }
  const scanKind: PriceKind =
    chosen && scanReadingsFor(chosen, frameSize).some((r) => r.kind === "from") ? "from" : "exact";

  // Developing is part of every job unless the scan says it includes it.
  let total: number | null = null;
  let devUnknown = false;
  if (job.scan === "none") {
    if (devPrice === null) return noMatch(lab, devPrice, devKind, turnaround);
    total = devPrice;
  } else if (chosen) {
    const includesDev = chosen.includes_dev;
    if (includesDev === true) {
      total = scanPrice;
    } else if (includesDev === false) {
      if (devPrice === null) return noMatch(lab, devPrice, devKind, turnaround);
      total = devPrice + scanPrice;
    } else {
      // unknown: the scan may or may not include developing (plan 2.2).
      total = devPrice === null ? null : devPrice + scanPrice;
      devUnknown = true;
    }
  }

  const scanMatch: ScanMatch | null = chosen
    ? {
        scan: chosen,
        price: scanPrice,
        kind: scanKind,
        resolution: resolutionFor(chosen, job.format, frameSize),
      }
    : null;

  return {
    lab,
    canDo: true,
    total,
    kind: scanMatch && scanMatch.kind === "from" ? "from" : devKind,
    devUnknown,
    dev: devPrice,
    devKind,
    scan: scanMatch,
    turnaround,
  };
}

function noMatch(lab: Lab, dev: number | null, devKind: PriceKind, turnaround: string | null): JobMatch {
  return {
    lab,
    canDo: false,
    total: null,
    kind: "exact",
    devUnknown: false,
    dev,
    devKind,
    scan: null,
    turnaround,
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
