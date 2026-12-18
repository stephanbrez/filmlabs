import { describe, expect, it } from "vitest";
import {
  DETAIL_BEYOND_35MM,
  DETAIL_FULL,
  DETAIL_LESS_THAN_35MM,
  DETAIL_PARTIAL,
  P35_MP,
  bitsPerChannel,
  deriveResolution,
  fullDetailMp,
  hasSpecialty,
  lastVerified,
  matchJob,
  priceChangeInfo,
  resolutionFor,
  resolutionLabel,
  jobPagePaths,
  parseJobPagePath,
  quoteForUse,
  devPriceFor,
  rollScansFor,
  scanCandidates,
  scanPriceFor,
  specialtyFullDetail,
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
  scan: "online",
  ...patch,
});

describe("scan levels (plan 6.5.3)", () => {
  it("online level needs a 1080 px short side", () => {
    expect(deriveResolution({ pixels: [1620, 1080] }, "35mm", ["35mm"], null, null).online).toBe(
      true,
    );
    const below = deriveResolution({ pixels: [1600, 1079] }, "35mm", ["35mm"], null, null);
    expect(below.online).toBe(false);
    expect(below.print_size).toBeNull();
    expect(below.detail).toBe(DETAIL_PARTIAL);
    expect(deriveResolution({ not_published: "tier name only" }, "35mm", ["35mm"], null, null).online).toBeNull();
  });
  it("largest print is judged at 300 DPI", () => {
    expect(deriveResolution({ pixels: [4000, 6000] }, "35mm", ["35mm"], null, null).print_size).toEqual([11, 14]);
    // Online but no standard print: 1440x1080 fills nothing at 300 DPI.
    const onlineOnly = deriveResolution({ pixels: [1440, 1080] }, "35mm", ["35mm"], null, null);
    expect(onlineOnly.print_size).toBeNull();
    expect(onlineOnly.online).toBe(true);
  });
  it("detail levels: full, partial, beyond 35mm, less than 35mm", () => {
    expect(deriveResolution({ dpi: 4000 }, "35mm", ["35mm"], null, null).detail).toBe(DETAIL_FULL);
    expect(deriveResolution({ dpi: 2000 }, "35mm", ["35mm"], null, null).detail).toBe(DETAIL_PARTIAL);
    expect(deriveResolution({ dpi: 2000 }, "120", ["120"], null, null, "6x9").detail).toBe(
      DETAIL_BEYOND_35MM,
    );
    expect(deriveResolution({ dpi: 2000 }, "120", ["120"], null, null, "6x6").detail).toBe(
      DETAIL_LESS_THAN_35MM,
    );
  });
  it("P35 and the 6x7 full-detail minimum", () => {
    expect(P35_MP).toBeCloseTo(21.4, 1);
    expect(fullDetailMp("120", "6x7")).toBeCloseTo(96.5, 1);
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
      print_size: [5, 7],
      online: true,
    });
    expect(derive({ megapixels: 6.1 })).toMatchObject({ confidence: "exact", print_size: [5, 7] });
  });
  it("S2: short side converts for every frame size", () => {
    expect(derive({ short_side_px: 1000 })).toMatchObject({
      mp: expect.closeTo(1.5, 3),
      confidence: "converted",
      rule: "S2",
      online: false,
      print_size: null,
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
      print_size: [5, 7],
      effective_dpi: 2400,
    });
  });
  it("S4: another frame shape keeps the short side, estimated", () => {
    const six6 = derive({ pixels: [4492, 6774] }, "120", null, null, "6x6");
    expect(six6).toMatchObject({
      rule: "S4",
      confidence: "estimated",
      mp: expect.closeTo(20.18, 0.01),
      detail: DETAIL_LESS_THAN_35MM,
    });
    // Same-shape frames fall under S1: 6x9 is 3:2 like 35mm.
    const six9 = derive({ pixels: [4492, 6774] }, "120", null, null, "6x9");
    expect(six9).toMatchObject({
      rule: "S1",
      confidence: "exact",
      detail: DETAIL_BEYOND_35MM,
    });
  });
  it("S6: TIFF file size, range without depth, one reading with depth", () => {
    expect(derive({ file_size_mb: 48 }, "35mm", "tiff", null)).toMatchObject({
      mp: 8,
      mp_high: 16,
      confidence: "range",
      rule: "S6",
      print_size: [5, 7],
      print_size_high: [8, 10],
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
      print_size: null,
      online: null,
      detail: null,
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
      print_size: [11, 14],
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
    expect(resolutionLabel(derive({ pixels: [3024, 2005] }))).toBe("Prints to 5×7 · 6.1 MP");
    expect(resolutionLabel(derive({ pixels: [4492, 6774] }, "120", null, null, "6x6"))).toBe(
      "≈ Prints to 11×14",
    );
    expect(
      resolutionLabel(derive({ file_size_mb: 48 }, "35mm", "tiff", null)),
    ).toBe("Prints to 5×7–8×10");
  });
});

describe("job totals", () => {
  it("develop-only job uses the developing price", () => {
    const m = matchJob(lab, job({ scan: "none" }));
    expect(m.total).toBe(8);
    expect(m.devUnknown).toBe(false);
  });

  it("scan including dev is the scan price alone", () => {
    const m = matchJob(lab, job({ scan: "cheapest" }));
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
    const m = matchJob(lab2, job({ scan: "cheapest" }));
    expect(m.total).toBe(26);
    expect(m.devUnknown).toBe(true);
  });

  it("prints use filters by print size", () => {
    const m = matchJob(lab, job({ format: "120", process: "c41", scan: "prints-8x10" }));
    // 50 MB 48-bit TIFF = 8.33 MP on 6x6 → prints to 5x7 only.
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

describe("ended services (plan 6.5: discontinued, history kept)", () => {
  const endedLab: Lab = {
    ...crcLab,
    developing: crcLab.developing.map((d) => ({ ...d, ended: "2026-06-30" })),
    roll_scans: crcLab.roll_scans.map((s) => ({ ...s, ended: "2026-06-30" })),
  };
  it("excludes ended entries from current quotes", () => {
    expect(devPriceFor(endedLab, "35mm", "c41")).toBeUndefined();
    expect(rollScansFor(endedLab, "35mm", "c41")).toEqual([]);
    expect(standardQuotes(endedLab, "35mm", "c41").dev_only).toBeNull();
    expect(standardQuotes(endedLab, "35mm", "c41").cheapest).toBeNull();
  });
  it("keeps the readings as history", () => {
    expect(lastVerified(endedLab)).toBe("2026-12-08");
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
    expect(res?.print_size).toEqual([5, 7]);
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
    // 4.5 MB JPEG sets no size (S7), so only *cheapest scan, any size*
    // can quote it; uses that need a size have none.
    const quote = quotes.cheapest;
    expect(quote?.total).toBe(18.5);
    expect(quote?.path).toBe("separate");
    expect(quote?.devPart).toBe(8.5);
    expect(quote?.scanPart).toBe(10);
    expect(quote?.implied).toBe(false);
    expect(quote?.otherTotal).toBe(18.9); // the bundle, kept for the note
    expect(quotes.online).toBeNull();
    expect(quotes.biggest).toBeNull();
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
    const m = matchJob(lab2, job({ scan: "cheapest" }));
    expect(m.total).toBe(12);
    expect(m.scan?.path).toBe("bundle");
  });
  it("biggest ignores an option that fills no print at a frame size", () => {
    // The 6x6 case (Exposure Therapy): the unsized option must not win.
    const lab120: Lab = {
      ...crcLab,
      roll_scans: [
        {
          label: "Basic",
          formats: ["120"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "jpeg",
          resolution: { pixels: [1640, 1665] },
          price: [reading(11, "2026-12-08")],
        },
        {
          label: "Premium",
          formats: ["120"],
          processes: ["c41"],
          includes_dev: true,
          billing: "per_roll",
          file_type: "tiff",
          bit_depth: 8,
          resolution: { pixels: [3152, 3200] }, // prints to 8x10
          price: [reading(16, "2026-12-08")],
        },
      ],
    };
    const biggest = matchJob(lab120, job({ format: "120", frameSize: "6x6", scan: "biggest" }));
    expect(biggest.scan?.scan.label).toBe("Premium");
  });

  it("biggest picks the largest print, not the most expensive option", () => {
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
          resolution: { file_size_mb: 9 }, // 3 MP, prints to 4x6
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
          resolution: { file_size_mb: 48 }, // 16 MP, prints to 8x10
          price: [reading(20, "2026-12-08")],
        },
      ],
    };
    expect(matchJob(lab2, job({ scan: "cheapest" })).total).toBe(10);
    const biggest = matchJob(lab2, job({ scan: "biggest" }));
    expect(biggest.scan?.scan.label).toBe("Pricier large");
    expect(biggest.total).toBe(20);
  });
  it("prints use takes the lowest total among scans that fill the print", () => {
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
          resolution: { file_size_mb: 33 }, // 11 MP, prints to 8x10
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
          resolution: { file_size_mb: 96 }, // 32 MP, prints to 11x14
          price: [reading(18, "2026-12-08")],
        },
      ],
    };
    const m = matchJob(lab2, job({ scan: "prints-8x10" }));
    expect(m.total).toBe(18); // the 11x14 option also fills 8x10 and is cheaper
  });
  it("develop-only job needs a developing price", () => {
    expect(matchJob(crcLab, job({ scan: "none" })).total).toBe(8.5);
    // Without a dev price a dev-only job and a separate scan cannot be
    // quoted; the bundle can still be bought.
    const noDev: Lab = { ...crcLab, developing: [], roll_scans: [crcLab.roll_scans[1]] };
    expect(matchJob(noDev, job({ scan: "none" })).canDo).toBe(false);
    expect(matchJob(noDev, job({ scan: "cheapest" })).canDo).toBe(false);
    const bundleOnly: Lab = { ...crcLab, developing: [] };
    expect(matchJob(bundleOnly, job({ scan: "cheapest" })).total).toBe(18.9);
  });
  it("unknown includes_dev without a dev price still can do the job", () => {
    const lab2: Lab = {
      ...crcLab,
      developing: [],
      roll_scans: [{ ...crcLab.roll_scans[0], includes_dev: "unknown" as const }],
    };
    const m = matchJob(lab2, job({ scan: "cheapest" }));
    expect(m.canDo).toBe(true);
    expect(m.total).toBeNull();
    expect(m.devUnknown).toBe(true);
  });
});

describe("120 detail grouping (plan 2.1)", () => {
  // Mirrors tests/unit/test_derive.py::detail_group_lab.
  const groupLab: Lab = {
    slug: "group-lab",
    name: "Group Lab",
    status: "open",
    locations: [{ address: "1 Test St", area: "brooklyn" }],
    delivery: [],
    developing: [{ format: "120", process: "c41", price: [reading(10, "2026-12-08")] }],
    roll_scans: [
      {
        label: "Small",
        formats: ["120"],
        processes: ["c41"],
        includes_dev: true,
        billing: "per_roll",
        file_type: "tiff",
        bit_depth: 8,
        resolution: { file_size_mb: 33 }, // 11 MP on 6x6: 8x10, "Less detail"
        price: [reading(20, "2026-12-08")],
      },
      {
        label: "Large",
        formats: ["120"],
        processes: ["c41"],
        includes_dev: true,
        billing: "per_roll",
        file_type: "tiff",
        bit_depth: 8,
        resolution: { file_size_mb: 78 }, // 26 MP on 6x6: 11x14, "Beyond 35mm"
        price: [reading(22, "2026-12-08")],
      },
    ],
    specialty_scans: [],
    processing_equipment: [],
  };
  const job120 = job({ format: "120", frameSize: "6x6", scan: "prints-8x10" });

  it("quoteForUse picks the cheapest beyond-35mm scan for group 1", () => {
    const plain = quoteForUse(groupLab, "120", "c41", "6x6", "prints-8x10");
    expect(plain?.option?.label).toBe("Small");
    expect(plain?.total).toBe(20);
    const strict = quoteForUse(groupLab, "120", "c41", "6x6", "prints-8x10", 1);
    expect(strict?.option?.label).toBe("Large");
    expect(strict?.total).toBe(22);
    expect(quoteForUse(groupLab, "120", "c41", "6x6", "biggest", 1)).toEqual(
      quoteForUse(groupLab, "120", "c41", "6x6", "biggest"),
    );
  });
  it("matchJob honours minDetailRank", () => {
    const m = matchJob(groupLab, job120, 1);
    expect(m.total).toBe(22);
    expect(m.scan?.scan.label).toBe("Large");
  });
});

describe("static job pages (plan 2.6)", () => {
  it("every path parses back into its job and use", () => {
    const paths = jobPagePaths();
    // 35mm: 3 processes; 120: 3 processes x (any + 4 frames); 7 uses
    // each, minus the online segment the bare path covers.
    expect(paths.length).toBe((3 + 3 * 5) * 7);
    for (const path of paths) {
      const parsed = parseJobPagePath(path);
      expect(parsed, path).not.toBeNull();
      expect(path.startsWith(`/prices/${parsed!.format}-${parsed!.process}`)).toBe(true);
    }
    expect(parseJobPagePath("/prices/35mm-c41")).toMatchObject({ use: "online", frameSize: null });
    expect(parseJobPagePath("/prices/120-c41-6x7/full-detail")).toMatchObject({
      format: "120",
      frameSize: "6x7",
      use: "full-detail",
    });
    expect(parseJobPagePath("/labs/crc")).toBeNull();
  });
});

describe("full detail via specialty scan (plan 2.1)", () => {
  const cameraLab = (specialty: Lab["specialty_scans"]): Lab => ({
    ...lab,
    specialty_scans: specialty,
  });
  const proCamera = (patch: Partial<Lab["specialty_scans"][number]> = {}): Lab["specialty_scans"][number] => ({
    type: "camera",
    label: "Pro Camera scan",
    billing: "per_frame",
    resolution: { megapixels: 100 },
    variants: [
      { formats: ["35mm", "120"], price: [reading(20, "2026-12-01")], quote_required: false },
      { formats: ["35mm", "120"], price: [reading(30, "2026-12-01")], quote_required: false },
    ],
    ...patch,
  });

  it("flags a sized per-frame camera scan at its cheapest variant", () => {
    expect(specialtyFullDetail(cameraLab([proCamera()]), "35mm", null)).toEqual({
      label: "Pro Camera scan",
      price: 20,
      kind: "exact",
    });
  });

  it("needs a published size", () => {
    expect(specialtyFullDetail(cameraLab([proCamera({ resolution: null })]), "35mm", null)).toBeNull();
  });

  it("skips quote-billed specialty scans", () => {
    expect(
      specialtyFullDetail(cameraLab([proCamera({ billing: "quote" })]), "35mm", null),
    ).toBeNull();
  });

  it("skips variants that don't cover the format", () => {
    expect(
      specialtyFullDetail(
        cameraLab([
          proCamera({
            variants: [{ formats: ["4x5"], price: [reading(20, "2026-12-01")], quote_required: false }],
          }),
        ]),
        "120",
        null,
      ),
    ).toBeNull();
  });
});
