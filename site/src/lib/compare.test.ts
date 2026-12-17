import { describe, expect, it } from "vitest";
import { siteData } from "../data";
import {
  buildCompareRows,
  compareHref,
  dataCompleteness,
  parseCompareState,
  stateToQuery,
  type CompareRow,
} from "./compare";
import type { Job } from "./derive";
import type { Lab, RollScan } from "./types";

const reading = (amount: number, date = "2026-12-01") => ({
  amount,
  kind: "exact" as const,
  date,
  source: { type: "website", url: "https://example.com" },
});

const city = siteData.city;
const now = new Date("2026-12-16T12:00:00Z");
const job: Job = { format: "35mm", frameSize: null, process: "c41", scan: "online" };

const lab = (patch: Partial<Lab>): Lab => ({
  slug: "lab",
  name: "Lab",
  status: "open",
  locations: [{ address: "1 Test St", area: "brooklyn" }],
  delivery: ["email"],
  developing: [{ format: "35mm", process: "c41", price: [reading(8)], turnaround: "3d" }],
  roll_scans: [],
  specialty_scans: [],
  processing_equipment: [],
  ...patch,
});

const rollScan = (label: string, price: number, spec: object): RollScan => ({
  label,
  formats: ["35mm"],
  processes: ["c41"],
  includes_dev: false,
  billing: "per_roll",
  file_type: "jpeg",
  resolution: spec as never,
  price: [reading(price)],
});

const cellText = (row: CompareRow, i = 0): string => row.cells[i]!.text;

describe("URL state (plan 2.5: shareable, finder param names)", () => {
  it("round-trips labs and job params", () => {
    const state = parseCompareState("?labs=a,b,c,a&f=120&fs=6x7&p=e6&s=biggest");
    expect(state.labs).toEqual(["a", "b", "c"]);
    expect(state.job).toEqual({ format: "120", frameSize: "6x7", process: "e6", scan: "biggest" });
    expect(parseCompareState(stateToQuery(state))).toEqual(state);
  });

  it("defaults and caps", () => {
    const d = parseCompareState("");
    expect(d.labs).toEqual([]);
    expect(d.job).toEqual({ format: "35mm", frameSize: null, process: "c41", scan: "online" });
    expect(parseCompareState("?labs=a,b,c,d,e").labs).toEqual(["a", "b", "c", "d"]);
    // an unknown scan or frame size falls back like the finder's
    expect(parseCompareState("?labs=a&s=nonsense&fs=6x6").job.scan).toBe("online");
    expect(parseCompareState("?labs=a&f=35mm&fs=6x6").job.frameSize).toBeNull();
    expect(compareHref(["a", "b"], d.job)).toBe("/compare?labs=a%2Cb&f=35mm&p=c41&s=online");
  });
});

describe("data completeness (plan 2.5)", () => {
  it("counts per option × format, percentage of known sizes", () => {
    const l = lab({
      roll_scans: [
        {
          ...rollScan("Std", 18, { megapixels: 12 }),
          formats: ["35mm", "120"],
        },
        rollScan("Tier", 12, { not_published: "High" }),
        // per-frame scans are not per-roll options
        { ...rollScan("Drum", 50, { megapixels: 90 }), billing: "per_frame" },
      ],
    });
    expect(dataCompleteness(l)).toEqual({ pct: 67, known: 2, total: 3 });
  });

  it("is null without per-roll options", () => {
    expect(dataCompleteness(lab({ roll_scans: [] }))).toBeNull();
    expect(
      dataCompleteness(lab({ roll_scans: [{ ...rollScan("Drum", 50, { megapixels: 90 }), billing: "per_frame" }] })),
    ).toBeNull();
  });
});

describe("price rows (plan 2.5)", () => {
  const cheap = lab({
    slug: "cheap",
    name: "Cheap Lab",
    roll_scans: [rollScan("Standard", 10, { megapixels: 12 })],
  });
  const dear = lab({
    slug: "dear",
    name: "Dear Lab",
    roll_scans: [rollScan("Standard", 14, { megapixels: 12 })],
  });

  it("marks the lowest total, never colour alone", () => {
    const rows = buildCompareRows([cheap, dear], job, city, now, new Map());
    const total = rows.priceRows[0];
    expect(total.label).toBe("Total");
    expect(total.cells.map((c) => c!.text)).toEqual(["$18", "$22"]);
    expect(total.lowest).toEqual([true, false]);
  });

  it("marks every equal-lowest lab on a tie", () => {
    const rows = buildCompareRows([cheap, cheap], job, city, now, new Map());
    expect(rows.priceRows[0].lowest).toEqual([true, true]);
  });

  it("shows option name, largest print, detail and depth", () => {
    const rows = buildCompareRows([cheap], job, city, now, new Map());
    expect(rows.priceRows.map((r) => r.label)).toEqual([
      "Total",
      "Option",
      "Largest print",
      "Detail",
      "Depth",
    ]);
    expect(cellText(rows.priceRows[1])).toBe("Standard");
    // 12 MP 35mm: 2828×4243 px -> 8×10 at 300 DPI, online level
    expect(cellText(rows.priceRows[2])).toBe("Prints to 8×10 · 12 MP");
    expect(cellText(rows.priceRows[3])).toBe("Partial detail");
    expect(cellText(rows.priceRows[4])).toBe("8-bit JPEG");
  });

  it("lists other options with print size and total, skipping the chosen one", () => {
    const two = lab({
      slug: "two",
      name: "Two Option Lab",
      roll_scans: [rollScan("Standard", 10, { megapixels: 12 }), rollScan("Large", 16, { megapixels: 30 })],
    });
    const rows = buildCompareRows([two, cheap], job, city, now, new Map());
    expect(rows.otherRows).toHaveLength(1); // "Large" only; both labs' "Standard" is chosen
    expect(rows.otherRows[0].label).toBe("Large");
    // 30 MP: 4472×6708 px -> 11×14 (16×20 needs a 16 in short side)
    expect(cellText(rows.otherRows[0])).toBe("Prints to 11×14 · 30 MP · $24");
    expect(rows.otherRows[0].cells[1]).toBeNull();
  });

  it("keeps a lab that cannot do the job as —", () => {
    const e6only = lab({
      slug: "e6only",
      name: "E6 Only",
      developing: [{ format: "35mm", process: "e6", price: [reading(14)], turnaround: "5d" }],
      roll_scans: [{ ...rollScan("Standard", 10, { megapixels: 12 }), processes: ["e6"] }],
    });
    const rows = buildCompareRows([cheap, e6only], job, city, now, new Map());
    expect(cellText(rows.priceRows[0], 1)).toBe("—");
    expect(cellText(rows.priceRows[1], 1)).toBe("—");
    expect(rows.otherRows).toHaveLength(0);
  });
});

describe("non-price rows (plan 2.5)", () => {
  const info = lab({
    slug: "info",
    name: "Info Lab",
    delivery: ["email", "usb"],
    minimum_charge: 20,
    roll_scans: [
      {
        ...rollScan("Std", 18, { megapixels: 12 }),
        formats: ["35mm", "120"],
        scanner: "noritsu-hs1800",
      },
    ],
    specialty_scans: [
      {
        type: "drum",
        label: "Drum scan",
        billing: "quote",
        scanner: "hasselblad-flextight",
        variants: [{ formats: ["35mm"], quote_required: true }],
      },
    ],
    processing_equipment: ["noritsu-hs1800"],
    sheet_film: { develops: ["bw"], sizes: ["4x5", "8x10"], price_per_sheet: [reading(12)] },
  });

  const rows = buildCompareRows(
    [info],
    job,
    city,
    now,
    new Map([
      ["noritsu-hs1800", "Noritsu HS-1800"],
      ["hasselblad-flextight", "Hasselblad Flextight"],
    ]),
  );

  const get = (label: string): string => {
    const row = rows.infoRows.find((r) => r.label === label);
    expect(row, label).toBeDefined();
    return cellText(row!);
  };

  it("turnaround per process", () => {
    expect(get("Turnaround")).toBe("C-41 3-day");
  });

  it("scanners from roll, specialty and processing equipment, deduped", () => {
    expect(get("Scanner(s)")).toBe("Noritsu HS-1800 · Hasselblad Flextight");
  });

  it("delivery, minimum charge, specialty, sheet film, area", () => {
    expect(get("Delivery")).toBe("Email · USB");
    expect(get("Minimum charge")).toBe("$20 per order");
    expect(get("Specialty scans")).toBe("Drum scan");
    expect(get("Sheet film")).toBe("4x5, 8x10 · $12/sheet");
    expect(get("Area")).toBe("brooklyn");
  });

  it("open now, last verified, completeness", () => {
    expect(get("Open now")).toBe("—"); // no hours published
    expect(get("Last verified")).toBe("checked 15 days ago");
    expect(get("Data completeness")).toBe("100% (2 of 2)");
  });
});
