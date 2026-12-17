// Compare labs (plan 2.5): pure logic behind the compare island. The
// pinned labs and the job live in the URL (the finder's job params, so
// links round-trip) and a localStorage mirror feeds the finder's
// "+ Compare" buttons.
import {
  lastVerified,
  matchJob,
  publishedText,
  resolutionFor,
  resolutionLabel,
  resolutionSpecFor,
  scanCandidates,
  type Job,
  type JobMatch,
  type ScanChoice,
  type ScanResolution,
} from "./derive";
import { ageText, money, priceText } from "./format";
import {
  DELIVERY_LABELS,
  FRAME_SIZES,
  PROCESS_LABELS,
  PROCESSES,
  USE_CHOICES,
  turnaroundText,
} from "./jobChoices";
import { isOpenNow } from "./hours";
import type { City, Lab, Process, RollFormat, RollScan } from "./types";

export const MAX_LABS = 4;

export interface CompareState {
  labs: string[];
  job: Job;
}

/** /compare?labs=a,b — labs capped at 4, job params as the finder's. */
export function parseCompareState(search: string): CompareState {
  const p = new URLSearchParams(search);
  const labs: string[] = [];
  for (const slug of (p.get("labs") ?? "").split(",")) {
    if (slug && !labs.includes(slug) && labs.length < MAX_LABS) labs.push(slug);
  }
  const format = (p.get("f") === "120" ? "120" : "35mm") as RollFormat;
  const scanRaw = p.get("s") ?? "online";
  const scan = (
    USE_CHOICES.some((c) => c.value === scanRaw) || /^prints-\d+x\d+$/.test(scanRaw)
      ? scanRaw
      : "online"
  ) as ScanChoice;
  const process = (PROCESSES.some((c) => c.value === p.get("p")) ? p.get("p") : "c41") as Process;
  return {
    labs,
    job: {
      format,
      frameSize:
        format === "120" && FRAME_SIZES.includes(p.get("fs") as never) ? p.get("fs")! : null,
      process,
      scan,
    },
  };
}

export function stateToQuery(state: CompareState): string {
  const p = new URLSearchParams();
  if (state.labs.length) p.set("labs", state.labs.join(","));
  p.set("f", state.job.format);
  if (state.job.frameSize) p.set("fs", state.job.frameSize);
  p.set("p", state.job.process);
  p.set("s", state.job.scan);
  return p.toString();
}

/** Where a pin toggle sends the browser: /compare with `labs` set. */
export function compareHref(labs: string[], job: Job): string {
  return `/compare?${stateToQuery({ labs, job })}`;
}

// Pin mirror (plan 2.5): the compare island keeps its pinned labs here;
// the finder's pin buttons read it to show pressed state and the cap.
const PIN_KEY = "filmlabs:compare";

export function readPins(): string[] {
  if (typeof localStorage === "undefined") return [];
  try {
    const v = JSON.parse(localStorage.getItem(PIN_KEY) ?? "null");
    return Array.isArray(v)
      ? v.filter((s): s is string => typeof s === "string").slice(0, MAX_LABS)
      : [];
  } catch {
    return [];
  }
}

export function writePins(labs: string[]): void {
  try {
    localStorage.setItem(PIN_KEY, JSON.stringify(labs));
  } catch {
    // storage unavailable (private mode): the mirror is lost, nothing breaks
  }
}

/** Share of the lab's per-roll scan options (per option × format) with
 * a published size (plan 2.5). Null when there are no per-roll options. */
export function dataCompleteness(
  lab: Lab,
): { pct: number; known: number; total: number } | null {
  let known = 0;
  let total = 0;
  for (const scan of lab.roll_scans) {
    if (scan.billing !== "per_roll") continue;
    for (const format of scan.formats) {
      total++;
      if (resolutionFor(scan, format).mp != null) known++;
    }
  }
  return total ? { pct: Math.round((known / total) * 100), known, total } : null;
}

export interface CompareCell {
  text: string;
  note?: string | null;
}

export interface CompareRow {
  label: string;
  cells: (CompareCell | null)[]; // one per lab; null = not that lab's cell
  /** Total row: every lab whose total ties for the lowest (plan 2.5). */
  lowest?: boolean[];
}

export interface CompareData {
  matches: JobMatch[];
  priceRows: CompareRow[];
  otherRows: CompareRow[];
  infoRows: CompareRow[];
}

/** Largest-print text, the lab page's label logic (plan 2.2). */
function printText(scan: RollScan, job: Job, res: ScanResolution): string {
  if (res.print_size != null) return resolutionLabel(res) ?? "—";
  if (res.online === true) return "Online only";
  if (res.online === false) return "Below online size: may look soft on social media";
  const listed = publishedText(resolutionSpecFor(scan, job.format, job.frameSize));
  return listed ? `Size not published (lab lists: ${listed})` : "Size not published";
}

/** Every compare-table row for the pinned labs (plan 2.5). */
export function buildCompareRows(
  labs: Lab[],
  job: Job,
  city: City,
  now: Date,
  equipmentById: Map<string, string>,
): CompareData {
  const matches = labs.map((lab) => matchJob(lab, job));
  const cell = (text: string, note: string | null = null): CompareCell => ({ text, note });

  const totals = matches.map((m) => m.total);
  const priced = totals.filter((t): t is number => t != null);
  const minTotal = priced.length ? Math.min(...priced) : null;
  const lowest = totals.map((t) => t != null && t === minTotal);

  const priceRows: CompareRow[] = [
    {
      label: "Total",
      lowest,
      cells: matches.map((m) =>
        m.total != null
          ? cell(
              priceText(m.total, m.kind, city.locale, city.currency),
              m.devUnknown
                ? "may exclude developing"
                : m.kind === "from"
                  ? "lab publishes only a minimum"
                  : null,
            )
          : cell("—"),
      ),
    },
    {
      label: "Option",
      cells: matches.map((m) =>
        cell(m.scan ? m.scan.scan.label : m.canDo ? "develop only" : "—"),
      ),
    },
    {
      label: "Largest print",
      cells: matches.map((m) =>
        m.scan ? cell(printText(m.scan.scan, job, m.scan.resolution!)) : cell("—"),
      ),
    },
    {
      label: "Detail",
      cells: matches.map((m) => {
        const res = m.scan?.resolution;
        return cell(
          res?.detail != null
            ? `${res.confidence === "estimated" ? "≈ " : ""}${res.detail}`
            : "—",
        );
      }),
    },
    {
      label: "Depth",
      cells: matches.map((m) => {
        const res = m.scan?.resolution;
        return cell(res ? (res.confidence === "range" ? "8- or 16-bit" : (res.depth ?? "—")) : "—");
      }),
    },
  ];

  // The lab's other per-roll options that can do the job: one row per
  // option, print size and total (plan 2.5). The chosen option is skipped.
  const otherRows: CompareRow[] = [];
  matches.forEach((m, i) => {
    const chosen = m.scan?.scan ?? null;
    for (const q of scanCandidates(m.lab, job.format, job.process, job.frameSize)) {
      if (q.option === chosen) continue;
      const print = q.resolution
        ? printText(q.option!, job, q.resolution)
        : "Size not published";
      otherRows.push({
        label: q.option!.label,
        cells: matches.map((_, j) =>
          j === i
            ? cell(
                `${print} · ${q.total != null ? priceText(q.total, q.kind, city.locale, city.currency) : "—"}`,
              )
            : null,
        ),
      });
    }
  });

  const info = (label: string, value: (lab: Lab) => string): CompareRow => ({
    label,
    cells: labs.map((lab) => cell(value(lab))),
  });

  const scannersOf = (lab: Lab): string => {
    const ids: string[] = [];
    for (const s of lab.roll_scans) if (s.scanner) ids.push(s.scanner);
    for (const s of lab.specialty_scans) if (s.scanner) ids.push(s.scanner);
    ids.push(...lab.processing_equipment);
    const names = [...new Set(ids)].map((id) => equipmentById.get(id) ?? id);
    return names.length ? names.join(" · ") : "—";
  };

  const openText = (lab: Lab): string => {
    const open = lab.locations
      .filter((l) => l.hours)
      .map((l) => isOpenNow(l.hours!, now, city.timezone));
    if (!open.length || open.every((v) => v == null)) return "—";
    return open.includes(true) ? "Open now" : "Closed now";
  };

  const sheetText = (lab: Lab): string => {
    const sf = lab.sheet_film;
    if (!sf?.sizes.length) return "—";
    const price = sf.price_per_sheet?.length
      ? ` · ${money(sf.price_per_sheet[0].amount, city.locale, city.currency)}/sheet`
      : "";
    return `${sf.sizes.join(", ")}${price}`;
  };

  const infoRows: CompareRow[] = [
    info(
      "Turnaround",
      (lab) =>
        [...new Set(
          lab.developing
            .filter((d) => d.turnaround)
            .map((d) => `${PROCESS_LABELS[d.process]} ${turnaroundText(d.turnaround ?? null)}`),
        )]
          .join(" · ") || "—",
    ),
    info("Scanner(s)", scannersOf),
    info("Delivery", (lab) => lab.delivery.map((d) => DELIVERY_LABELS[d] ?? d).join(" · ") || "—"),
    info(
      "Minimum charge",
      (lab) =>
        lab.minimum_charge != null
          ? `${money(lab.minimum_charge, city.locale, city.currency)} per order`
          : "—",
    ),
    info("Specialty scans", (lab) => lab.specialty_scans.map((s) => s.label).join(" · ") || "—"),
    info("Sheet film", sheetText),
    info("Area", (lab) => lab.locations.map((l) => l.area).filter(Boolean).join(" · ") || "—"),
    info("Open now", openText),
    info("Last verified", (lab) => {
      const v = lastVerified(lab);
      return v ? ageText(v, now) : "—";
    }),
    info("Data completeness", (lab) => {
      const dc = dataCompleteness(lab);
      return dc ? `${dc.pct}% (${dc.known} of ${dc.total})` : "—";
    }),
  ];

  return { matches, priceRows, otherRows, infoRows };
}
