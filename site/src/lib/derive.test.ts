import { describe, expect, it } from "vitest";
import {
  CLASS_RANK,
  bitsPerChannel,
  deriveResolution,
  hasSpecialty,
  lastVerified,
  matchJob,
  priceChangeInfo,
  resolutionFor,
  resolutionLabel,
  scanCandidates,
  scanPriceFor,
  sizeClass,
  standardQuotes,
  type Job,
} from "./derive";
import { ageText, freshness, money, phoneText, priceText } from "./format";
import { hoursRows, isOpenNow } from "./hours";
import type { Lab, RollScan } from "./types";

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
      resolution: { file_size_mb: 18 },
      price: [reading(18, "2026-12-01")],
    },
    {
      label: "Large",
      formats: ["120"],
      processes: ["c41"],
      includes_dev: false,
      billing: "per_roll",
      file_type: "tiff",
      bit_depth: 16,
      resolution: { file_size_mb: 50 },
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

describe("size and depth from a resolution spec", () => {
  // Mirrors tests/unit/test_derive.py (plan 6.5.2 rules S1-S8, D1-D5).
  const derive = (
    spec: object,
    format = "35mm",
    fileType: string | null = null,
    bitDepth: number | null = null,
    frameSize: string | null = null,
  ) => deriveResolution(spec as never, format, [format], fileType, bitDepth, frameSize);

  it("S1: pixels are exact; a bare MP value reads as 3:2", () => {
    expect(derive({ pixels: [3024, 2005] })).toMatchObject({
      mp: expect.closeTo(6.063, 3),
      confidence: "exact",
      rule: "S1",
      size_class: "M",
    });
    expect(derive({ megapixels: 6.1 })).toMatchObject({ confidence: "exact", size_class: "M" });
  });
  it("S2: short side converts for every frame size", () => {
    expect(derive({ short_side_px: 1000 })).toMatchObject({
      mp: expect.closeTo(1.5, 3),
      confidence: "converted",
      rule: "S2",
      size_class: "S",
    });
    expect(derive({ short_side_px: 1000 }, "120", null, null, "6x6")).toMatchObject({
      mp: expect.closeTo(1.0, 3),
    });
  });
  it("S3: DPI converts through the frame mm", () => {
    expect(derive({ dpi: 2400 })).toMatchObject({
      pixels: [3402, 2268],
      mp: expect.closeTo(7.7, 0.05),
      confidence: "converted",
      rule: "S3",
      size_class: "M",
    });
  });
  it("S4: another frame shape keeps the short side, estimated", () => {
    const six6 = derive({ pixels: [4492, 6774] }, "120", null, null, "6x6");
    expect(six6).toMatchObject({
      rule: "S4",
      confidence: "estimated",
      mp: expect.closeTo(20.18, 0.01),
      size_class: "M",
    });
    // Same-shape frames fall under S1: 6x9 is 3:2 like 35mm.
    const six9 = derive({ pixels: [4492, 6774] }, "120", null, null, "6x9");
    expect(six9).toMatchObject({ rule: "S1", confidence: "exact", size_class: "L" });
  });
  it("S6: TIFF file size, range without depth, one reading with depth", () => {
    expect(derive({ file_size_mb: 48 }, "35mm", "tiff", null)).toMatchObject({
      mp: 8,
      mp_high: 16,
      confidence: "range",
      rule: "S6",
      size_class: "M",
      size_class_high: "L",
      depth: "TIFF, depth unknown",
    });
    expect(derive({ file_size_mb: 48 }, "35mm", "tiff", 8)).toMatchObject({
      mp: 16,
      confidence: "estimated",
      depth: "8-bit TIFF",
    });
    expect(derive({ file_size_mb: 48 }, "35mm", "tiff", 16)).toMatchObject({
      mp: 8,
      depth: "16-bit TIFF",
    });
  });
  it("S7: JPEG and raw file sizes never set size", () => {
    expect(derive({ file_size_mb: 20 }, "35mm", "jpeg", null)).toMatchObject({
      mp: null,
      size_class: null,
      rule: "S7",
    });
    expect(derive({ file_size_mb: 20 }, "35mm", "raw", null)).toMatchObject({ depth: "raw" });
  });
  it("S8: not_published is unknown", () => {
    expect(derive({ not_published: "tier name only: High" })).toMatchObject({
      mp: null,
      confidence: "unknown",
      rule: "S8",
    });
  });
  it("D1-D5: depth by file type, stated depth, D3 bytes per pixel", () => {
    expect(derive({ pixels: [3000, 2000] }, "35mm", "jpeg", null)).toMatchObject({
      depth: "8-bit JPEG",
      depth_level: 0,
    });
    expect(derive({ pixels: [3000, 2000] }, "35mm", "tiff", 16)).toMatchObject({
      depth: "16-bit TIFF",
      depth_level: 2,
    });
    // D3: 6774x4492 px is 30.43 MP; 90 MB -> ~2.96 bytes/px = 8-bit.
    expect(derive({ pixels: [6774, 4492], file_size_mb: 90 }, "35mm", "tiff", null)).toMatchObject({
      depth: "8-bit TIFF",
      size_class: "XL",
    });
    expect(derive({ pixels: [6774, 4492], file_size_mb: 180 }, "35mm", "tiff", null)).toMatchObject({
      depth: "16-bit TIFF",
    });
    // Outside both bands: no depth, plus a warning.
    expect(derive({ pixels: [6774, 4492], file_size_mb: 30 }, "35mm", "tiff", null)).toMatchObject({
      depth: null,
      depth_warning: expect.stringContaining("bytes per pixel"),
    });
    expect(derive({ pixels: [3000, 2000] }, "35mm", "raw", null)).toMatchObject({ depth: "raw" });
    expect(derive({ pixels: [3000, 2000] }, "35mm", null, null)).toMatchObject({ depth: null });
  });
  it("normalises total-bit depths to per channel (plan 6.2)", () => {
    expect(bitsPerChannel(24)).toBe(8);
    expect(bitsPerChannel(48)).toBe(16);
    expect(bitsPerChannel(8)).toBe(8);
    expect(bitsPerChannel(null)).toBeNull();
  });
  it("resolutionLabel marks confidence (plan 2.2)", () => {
    expect(resolutionLabel(derive({ pixels: [3024, 2005] }))).toBe("M · 6.1 MP");
    expect(resolutionLabel(derive({ pixels: [4492, 6774] }, "120", null, null, "6x6"))).toBe("≈M");
    expect(
      resolutionLabel(derive({ file_size_mb: 48 }, "35mm", "tiff", null)),
    ).toBe("M–L");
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
    const scan: RollScan = {
      ...lab.roll_scans[1],
      variants: [
        { frame_sizes: ["645"], resolution: { pixels: [2344, 3200] as [number, number] }, price: [reading(16, "2026-12-01")] },
        { frame_sizes: ["6x6"], resolution: { pixels: [3152, 3200] as [number, number] }, price: [reading(16, "2026-12-01")] },
      ],
    };
    const six45 = resolutionFor(scan, "120", "645");
    expect(six45?.pixels).toEqual([2344, 3200]);
    expect(six45?.confidence).toBe("exact");
    expect(resolutionFor(scan, "120", "6x6")?.pixels).toEqual([3152, 3200]);
    // Without a frame size the option-level file-size reading is used.
    expect(resolutionFor(scan, "120")?.mp).toBeCloseTo(8.33, 1);
    expect(resolutionFor(scan, "120")?.confidence).toBe("estimated");
  });
  it("ranks classes", () => {
    expect(CLASS_RANK).toEqual({ S: 0, M: 1, L: 2, XL: 3 });
  });
});

// --- Standard quotes (plan 6.5.1) --------------------------------------------
//
// CRC (data/labs/crc.yaml) is the plan's worked example: with developing
// at $8.50, the 35mm C-41 low-res quote is the separate path, $18.50,
// with a note that the bundle ($18.90) is $0.40 more (plan 6.6).

const crcLab: Lab = {
  slug: "crc",
  name: "CRC",
  status: "open",
  locations: [{ address: "73 Ludlow St", area: "manhattan" }],
  delivery: [],
  developing: [{ format: "35mm", process: "c41", price: [reading(8.5, "2026-12-08")] }],
  roll_scans: [
    {
      label: "Process + low-res scan (4.5 MB)",
      formats: ["35mm"],
      processes: ["c41"],
      includes_dev: true,
      billing: "per_roll",
      file_type: "jpeg",
      resolution: { file_size_mb: 4.5 },
      price: [reading(18.9, "2026-12-08")],
    },
    {
      label: "Scan only, low-res (4.5 MB)",
      formats: ["35mm"],
      processes: ["c41"],
      includes_dev: false,
      billing: "per_roll",
      file_type: "jpeg",
      resolution: { file_size_mb: 4.5 },
      price: [reading(10, "2026-12-08")],
    },
  ],
  specialty_scans: [],
  processing_equipment: [],
};

describe("standard quotes", () => {
  it("prices the CRC worked example via the separate path", () => {
    const quotes = standardQuotes(crcLab, "35mm", "c41");
    // 4.5 MB JPEG sets no size (S7), so the quote sits at "unknown"
    // until the data sweep records the lab's pixel dimensions.
    const quote = quotes.unknown;
    expect(quote?.total).toBe(18.5);
    expect(quote?.path).toBe("separate");
    expect(quote?.devPart).toBe(8.5);
    expect(quote?.scanPart).toBe(10);
    expect(quote?.implied).toBe(false);
    expect(quote?.otherTotal).toBe(18.9); // the bundle, kept for the note
  });
  it("marks the bundle's scan part as implied", () => {
    const bundle = scanCandidates(crcLab, "35mm", "c41").find((q) => q.path === "bundle");
    expect(bundle?.total).toBe(18.9);
    expect(bundle?.scanPart).toBeCloseTo(10.4, 10);
    expect(bundle?.implied).toBe(true);
  });
  it("ranks candidates by total, not by scan price", () => {
    // The bundle at $12 beats dev $8.50 + scan-only $10.
    const lab2: Lab = {
      ...crcLab,
      roll_scans: [
        { ...crcLab.roll_scans[0], price: [reading(12, "2026-12-08")] },
        { ...crcLab.roll_scans[1] },
      ],
    };
    const m = matchJob(lab2, job());
    expect(m.total).toBe(12);
    expect(m.scan?.path).toBe("bundle");
  });
  it("best picks the highest size class, not the most expensive option", () => {
    const lab2: Lab = {
      ...crcLab,
      roll_scans: [
        {
          label: "Cheap small",
          formats: ["35mm"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "tiff",
          bit_depth: 8,
          resolution: { file_size_mb: 9 }, // 3 MP -> S
          price: [reading(10, "2026-12-08")],
        },
        {
          label: "Pricier large",
          formats: ["35mm"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "tiff",
          bit_depth: 8,
          resolution: { file_size_mb: 48 }, // 16 MP -> M
          price: [reading(20, "2026-12-08")],
        },
      ],
    };
    expect(matchJob(lab2, job()).total).toBe(10);
    const best = matchJob(lab2, job({ scan: "best" }));
    expect(best.scan?.scan.label).toBe("Pricier large");
    expect(best.total).toBe(20);
  });
  it("at least class M takes the lowest total among M and up", () => {
    const lab2: Lab = {
      ...crcLab,
      roll_scans: [
        {
          label: "M",
          formats: ["35mm"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "tiff",
          bit_depth: 8,
          resolution: { file_size_mb: 33 }, // 11 MP -> M
          price: [reading(20, "2026-12-08")],
        },
        {
          label: "L",
          formats: ["35mm"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "tiff",
          bit_depth: 8,
          resolution: { file_size_mb: 96 }, // 32 MP -> L
          price: [reading(18, "2026-12-08")],
        },
      ],
    };
    const m = matchJob(lab2, job({ scan: ">=M" }));
    expect(m.total).toBe(18); // the L option is cheaper than the M one
  });
  it("develop-only job needs a developing price", () => {
    expect(matchJob(crcLab, job({ scan: "none" })).total).toBe(8.5);
    // Without a dev price a dev-only job and a separate scan cannot be
    // quoted; the bundle can still be bought.
    const noDev: Lab = { ...crcLab, developing: [], roll_scans: [crcLab.roll_scans[1]] };
    expect(matchJob(noDev, job({ scan: "none" })).canDo).toBe(false);
    expect(matchJob(noDev, job()).canDo).toBe(false);
    const bundleOnly: Lab = { ...crcLab, developing: [] };
    expect(matchJob(bundleOnly, job()).total).toBe(18.9);
  });
  it("unknown includes_dev without a dev price still can do the job", () => {
    const lab2: Lab = {
      ...crcLab,
      developing: [],
      roll_scans: [{ ...crcLab.roll_scans[0], includes_dev: "unknown" as const }],
    };
    const m = matchJob(lab2, job());
    expect(m.canDo).toBe(true);
    expect(m.total).toBeNull();
    expect(m.devUnknown).toBe(true);
  });
});
