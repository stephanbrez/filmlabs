import { describe, expect, it } from "vitest";
import {
  CLASS_RANK,
  hasSpecialty,
  lastVerified,
  matchJob,
  megapixels,
  priceChangeInfo,
  resolutionFor,
  scanPriceFor,
  sizeClass,
  type Job,
} from "./derive";
import { ageText, freshness, money, phoneText, priceText } from "./format";
import { hoursRows, isOpenNow } from "./hours";
import type { Lab } from "./types";

// Mirrors the Python-side fixtures in tests/unit/test_derive.py; the
// two implementations must agree (plan 6.5).
const reading = (amount: number, date: string, kind: "exact" | "from" = "exact") => ({
  amount,
  kind,
  date,
  source: { type: "website", url: "https://example.com" },
});

const lab: Lab = {
  slug: "example-lab",
  name: "Example Lab",
  status: "open",
  locations: [
    {
      address: "1 Test St",
      area: "brooklyn",
      lat: 40.7,
      lng: -73.95,
      hours: "Mo-Fr 10:00-19:00; Sa-Su off",
      hours_verified: "2026-12-01",
    },
  ],
  delivery: ["email"],
  developing: [
    { format: "35mm", process: "c41", price: [reading(8, "2026-12-01")], turnaround: "3d" },
    { format: "35mm", process: "e6", price: [reading(14, "2026-12-01", "from")], turnaround: "5d" },
    { format: "120", process: "c41", price: [reading(10, "2026-12-01")], turnaround: "3d" },
  ],
  roll_scans: [
    {
      label: "Standard",
      formats: ["35mm"],
      processes: ["c41", "e6"],
      includes_dev: true,
      billing: "per_roll",
      file_type: "jpeg",
      file_size_mb: 18,
      price: [reading(18, "2026-12-01")],
    },
    {
      label: "Large",
      formats: ["120"],
      processes: ["c41"],
      includes_dev: false,
      billing: "per_roll",
      file_type: "tiff",
      bit_depth: 48,
      file_size_mb: 50,
      variants: [
        { frame_sizes: ["645", "6x6"], price: [reading(30, "2026-12-01")] },
        { frame_sizes: ["6x7", "6x9"], price: [reading(34, "2026-12-01")] },
      ],
    },
  ],
  specialty_scans: [],
  processing_equipment: [],
};

const job = (patch: Partial<Job> = {}): Job => ({
  format: "35mm",
  frameSize: null,
  process: "c41",
  scan: "cheapest",
  ...patch,
});

describe("size classes", () => {
  it("matches the plan 6.5 table", () => {
    expect(sizeClass(3.9, "35mm")).toBe("S");
    expect(sizeClass(4, "35mm")).toBe("M");
    expect(sizeClass(11.9, "35mm")).toBe("M");
    expect(sizeClass(12, "35mm")).toBe("L");
    expect(sizeClass(30, "35mm")).toBe("XL");
    expect(sizeClass(60, "120")).toBe("XL");
    expect(sizeClass(10, "4x5")).toBeNull();
  });
});

describe("megapixels", () => {
  it("estimates from file size, assuming depth by file type", () => {
    expect(megapixels(null, 12, null, "jpeg")).toEqual({ mp: 4, estimated: true });
    expect(megapixels(null, 12, null, "tiff")).toEqual({ mp: 2, estimated: true });
    expect(megapixels(null, 12, 24, "tiff")).toEqual({ mp: 4, estimated: false });
    expect(megapixels([4000, 4000], null, null, null)).toEqual({ mp: 16, estimated: false });
  });
});

describe("job totals", () => {
  it("develop-only job uses the developing price", () => {
    const m = matchJob(lab, job({ scan: "none" }));
    expect(m.total).toBe(8);
    expect(m.devUnknown).toBe(false);
  });

  it("scan including dev is the scan price alone", () => {
    const m = matchJob(lab, job());
    expect(m.total).toBe(18);
    expect(m.scan?.scan.label).toBe("Standard");
  });

  it("scan excluding dev adds the developing price", () => {
    const m = matchJob(lab, job({ format: "120", process: "c41", scan: "cheapest" }));
    expect(m.total).toBe(10 + 30); // cheapest variant, frame size any
  });

  it("unknown includes_dev marks the total", () => {
    const lab2: Lab = {
      ...lab,
      roll_scans: [
        { ...lab.roll_scans[0], includes_dev: "unknown" as const },
      ],
    };
    const m = matchJob(lab2, job());
    expect(m.total).toBe(26);
    expect(m.devUnknown).toBe(true);
  });

  it("at least size class M filters by class", () => {
    const m = matchJob(lab, job({ format: "120", process: "c41", scan: ">=L" }));
    // 50 MB 48-bit TIFF = 8.33 MP → S for 120 → no option qualifies.
    expect(m.canDo).toBe(false);
  });

  it("from prices propagate to the total", () => {
    const m = matchJob(lab, job({ process: "e6", scan: "none" }));
    expect(m.kind).toBe("from");
  });

  it("frame size picks the matching variant", () => {
    const m = matchJob(lab, job({ format: "120", process: "c41", scan: "cheapest", frameSize: "6x7" }));
    expect(m.total).toBe(10 + 34);
  });
});

describe("scan price helpers", () => {
  it("any frame size takes the cheapest variant", () => {
    const large = lab.roll_scans[1];
    expect(scanPriceFor(large)).toBe(30);
    expect(scanPriceFor(large, "6x9")).toBe(34);
  });
  it("uses the current reading, not the cheapest in history", () => {
    // A price drop must not let the old lower reading win (plan 6.2:
    // newest reading is the current price).
    const dropped = {
      ...lab.roll_scans[0],
      price: [reading(18, "2026-12-01"), reading(10, "2024-10-20")],
    };
    expect(scanPriceFor(dropped)).toBe(18);
  });
});

describe("last verified", () => {
  it("is the newest reading date", () => {
    expect(lastVerified(lab)).toBe("2026-12-01");
  });

  it("price change needs two readings", () => {
    expect(priceChangeInfo([reading(8, "2026-12-01")])).toBeNull();
    const change = priceChangeInfo([reading(8.49, "2026-12-01"), reading(8, "2024-10-20")]);
    expect(change?.change).toBeCloseTo(0.49, 10);
    expect(change?.since).toBe("2024-10-20");
  });
});

describe("open now", () => {
  // 2026-12-08 is a Tuesday.
  const tue = new Date("2026-12-08T15:00:00Z"); // 10:00 in New York
  it("is open during hours", () => {
    expect(isOpenNow("Mo-Fr 10:00-19:00; Sa-Su off", tue, "America/New_York")).toBe(true);
  });
  it("is closed before opening", () => {
    const early = new Date("2026-12-08T13:00:00Z"); // 08:00 in New York
    expect(isOpenNow("Mo-Fr 10:00-19:00; Sa-Su off", early, "America/New_York")).toBe(false);
  });
  it("handles Sunday off", () => {
    const sun = new Date("2026-12-13T15:00:00Z");
    expect(isOpenNow("Mo-Fr 10:00-19:00; Sa-Su off", sun, "America/New_York")).toBe(false);
  });
  it("returns null for unparseable hours", () => {
    expect(isOpenNow("nonsense", tue, "America/New_York")).toBeNull();
  });
  it("formats hours rows for display", () => {
    expect(hoursRows("Mo-Fr 10:00-19:00; Sa-Su 11:00-18:00")).toEqual([
      { days: "Mo–Fr", times: "10:00–19:00" },
      { days: "Sa–Su", times: "11:00–18:00" },
    ]);
  });
});

describe("formatting", () => {
  it("shows 'from' only for kind: from", () => {
    expect(priceText(18, "exact", "en-US", "USD")).toBe("$18");
    expect(priceText(8, "from", "en-US", "USD")).toBe("from $8");
    expect(money(12.5, "en-US", "USD")).toBe("$12.50");
  });
  it("ages and freshness", () => {
    const now = new Date("2026-12-08T12:00:00Z");
    expect(ageText("2026-12-08", now)).toBe("checked today");
    expect(ageText("2026-10-01", now)).toBe("checked 2 mo ago");
    expect(ageText("2024-12-08", now)).toBe("checked 2 yr ago");
    expect(freshness("2026-12-01", now)).toBe("fresh");
    expect(freshness("2024-12-01", now)).toBe("stale");
    expect(freshness("2026-06-01", now)).toBe("mid");
  });
  it("phones display in local format", () => {
    expect(phoneText("+17185550100", "US")).toBe("(718) 555-0100");
    expect(phoneText("+442071110000", "GB")).toBe("+442071110000");
  });
});

describe("specialty chips", () => {
  const equipment = new Map([
    ["howtek-4500", "drum"],
    ["flextight-x5", "virtual-drum"],
    ["epson-v850", "flatbed"],
  ]);
  it("detects drum from specialty scans and equipment", () => {
    const drumLab: Lab = {
      ...lab,
      specialty_scans: [
        {
          type: "drum",
          label: "Drum scan",
          billing: "per_frame",
          scanner: "howtek-4500",
          variants: [{ formats: ["35mm"], price: [reading(50, "2026-12-01")], quote_required: false }],
        },
      ],
    };
    expect(hasSpecialty(drumLab, "drum", equipment)).toBe(true);
    expect(hasSpecialty(drumLab, "flatbed", equipment)).toBe(false);
    expect(hasSpecialty(lab, "sheet", equipment)).toBe(false);
  });
});

describe("resolution for scans", () => {
  it("uses the smallest variant pixels", () => {
    const res = resolutionFor(lab.roll_scans[1], "120");
    expect(res?.mp).toBeCloseTo(8.33, 1);
    expect(res?.size_class).toBe("M");
  });
  it("uses the chosen frame size's published pixels", () => {
    const scan = {
      ...lab.roll_scans[1],
      variants: [
        { frame_sizes: ["645"], pixels: [2344, 3200] as [number, number], price: [reading(16, "2026-12-01")] },
        { frame_sizes: ["6x6"], pixels: [3152, 3200] as [number, number], price: [reading(16, "2026-12-01")] },
      ],
    };
    const six45 = resolutionFor(scan, "120", "645");
    expect(six45?.pixels).toEqual([2344, 3200]);
    expect(six45?.estimated).toBe(false);
    expect(resolutionFor(scan, "120", "6x6")?.pixels).toEqual([3152, 3200]);
    // Without a frame size the file-size estimate is used as before.
    expect(resolutionFor(scan, "120")?.mp).toBeCloseTo(8.33, 1);
  });
  it("ranks classes", () => {
    expect(CLASS_RANK).toEqual({ S: 0, M: 1, L: 2, XL: 3 });
  });
});
