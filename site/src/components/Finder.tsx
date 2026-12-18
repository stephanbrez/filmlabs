// Lab finder island (plan 2.1): job picker, filters, list, map, table.
// Job picker and filters live in the URL query string (plan 4.5).
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import type { SiteData } from "../lib/types";
import type { Process, RollFormat } from "../lib/types";
import {
  hasSpecialty,
  lastVerified,
  matchJob,
  pricePerMp,
  resolutionLabel,
  scanCandidates,
  specialtyFullDetail,
  type Job,
  type JobMatch,
  type ScanChoice,
} from "../lib/derive";
import { isOpenNow } from "../lib/hours";
import { dateText, priceText } from "../lib/format";
import LabCard from "./LabCard";
import FinderMap, { type MarkerLab } from "./FinderMap";
import { MAX_LABS, compareHref, readPins } from "../lib/compare";
import {
  DELIVERY_LABELS,
  FRAME_SIZES,
  PRINT_SIZES,
  PROCESSES,
  SPECIALTY_CHIPS,
  TURNAROUND_RANK,
  USE_CHOICES,
} from "../lib/jobChoices";
import "./finder.css";

interface State {
  job: Job;
  sort: "total" | "per-mp" | "distance";
  depth: string | null; // "tiff" = TIFF or better, "16" = 16-bit only
  detailOnly: boolean; // 120: "Keeps 120's extra detail only" (plan 2.1)
  area: string | null;
  openNow: boolean;
  turnaround: string | null;
  delivery: string[];
  specialties: string[];
  hideOff: boolean;
  view: "list" | "map" | "table";
}

function parseState(search: string): State {
  const p = new URLSearchParams(search);
  const format = (p.get("f") === "120" ? "120" : "35mm") as RollFormat;
  const scanRaw = p.get("s") ?? "online";
  const scan = (
    USE_CHOICES.some((c) => c.value === scanRaw) ||
    /^prints-\d+x\d+$/.test(scanRaw)
      ? scanRaw
      : "online"
  ) as ScanChoice;
  const process = (PROCESSES.some((c) => c.value === p.get("p")) ? p.get("p") : "c41") as Process;
  const view = (["list", "map", "table"].includes(p.get("view") ?? "") ? p.get("view") : "list") as State["view"];
  return {
    job: {
      format,
      frameSize: format === "120" && FRAME_SIZES.includes(p.get("fs") as never) ? p.get("fs")! : null,
      process,
      scan,
    },
    sort: (["total", "per-mp", "distance"].includes(p.get("sort") ?? "") ? p.get("sort") : "total") as State["sort"],
    depth: p.get("depth"),
    detailOnly: p.get("detail") === "1",
    area: p.get("area"),
    openNow: p.get("open") === "1",
    turnaround: p.get("ta"),
    delivery: (p.get("del") ?? "").split(",").filter(Boolean),
    specialties: (p.get("spec") ?? "").split(",").filter(Boolean),
    hideOff: p.get("show") !== "1", // default: hide labs that can't do the job
    view,
  };
}

function stateToQuery(state: State): string {
  const p = new URLSearchParams();
  p.set("f", state.job.format);
  if (state.job.frameSize) p.set("fs", state.job.frameSize);
  p.set("p", state.job.process);
  p.set("s", state.job.scan);
  p.set("sort", state.sort);
  if (state.depth) p.set("depth", state.depth);
  if (state.detailOnly) p.set("detail", "1");
  if (state.area) p.set("area", state.area);
  if (state.openNow) p.set("open", "1");
  if (state.turnaround) p.set("ta", state.turnaround);
  if (state.delivery.length) p.set("del", state.delivery.join(","));
  if (state.specialties.length) p.set("spec", state.specialties.join(","));
  if (!state.hideOff) p.set("show", "1");
  p.set("view", state.view);
  return p.toString();
}

// Defaults for SSR; the real URL state is parsed after mount (below) —
// Preact hydration does not patch attributes, so URL state applied in
// the initializer would leave stale SSR markup (pressed buttons, view).
const DEFAULT_STATE: State = {
  job: { format: "35mm", frameSize: null, process: "c41", scan: "online" },
  sort: "total",
  depth: null,
  detailOnly: false,
  area: null,
  openNow: false,
  turnaround: null,
  delivery: [],
  specialties: [],
  hideOff: true,
  view: "list",
};

export default function Finder({ data }: { data: SiteData }) {
  const [state, setState] = useState<State>(DEFAULT_STATE);
  const [selected, setSelected] = useState<string | null>(null);
  const [userPos, setUserPos] = useState<{ lat: number; lng: number } | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [geoNote, setGeoNote] = useState<string | null>(null);
  const [pins, setPins] = useState<string[]>([]);
  const synced = useRef(false);
  const now = useMemo(() => new Date(), []);
  const { city } = data;

  const equipmentCategories = useMemo(
    () => new Map(data.equipment.map((e) => [e.id, e.category])),
    [data.equipment],
  );

  // Read the shared URL once the island is live.
  useEffect(() => {
    setState(parseState(window.location.search));
  }, []);

  // Pinned labs live on the compare page's URL; this mirror drives the
  // pin buttons' pressed state and cap.
  useEffect(() => {
    setPins(readPins());
  }, []);

  // Pin toggle: /compare with the lab added or removed (plan 2.5).
  const togglePin = (slug: string) => {
    const next = pins.includes(slug)
      ? pins.filter((s) => s !== slug)
      : [...pins, slug].slice(0, MAX_LABS);
    setPins(next);
    window.location.assign(compareHref(next, state.job));
  };

  useEffect(() => {
    if (!synced.current) {
      synced.current = true; // don't clobber the URL the user arrived with
      return;
    }
    window.history.replaceState(null, "", `?${stateToQuery(state)}`);
  }, [state]);

  // Distance sort needs the user's location; ask once.
  useEffect(() => {
    if (state.sort !== "distance" || userPos || geoNote) return;
    if (!navigator.geolocation) {
      setGeoNote("Location unavailable — sorted by total price.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => setUserPos({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
      () => setGeoNote("Location denied — sorted by total price."),
    );
  }, [state.sort, userPos, geoNote]);

  // 120 detail grouping (plan 2.1): 120 with *Prints up to* or *Biggest
  // scan* splits the list by whether a scan that does the job also
  // keeps at least "Beyond 35mm" detail.
  const is120DetailJob =
    state.job.format === "120" &&
    state.job.scan !== "none" &&
    state.job.scan !== "cheapest" &&
    (state.job.scan.startsWith("prints-") || state.job.scan === "biggest");

  const { keeps, less, plain, unsized, offMatches, specialtyFlags } = useMemo(() => {
    const results = data.labs.map((lab) => {
      const match = matchJob(lab, state.job);
      // Group 1 shows the lab's cheapest scan that does the job *and*
      // keeps at least "Beyond 35mm" detail (plan 2.1).
      const strict = is120DetailJob ? matchJob(lab, state.job, 1) : null;
      return { lab, match, strict };
    });
    const displayed = (r: (typeof results)[number]): JobMatch =>
      r.strict && r.strict.canDo ? r.strict : r.match;
    const canDo = results.filter((r) => r.match.canDo);
    const filtered = canDo.filter((r) => {
      const m = displayed(r);
      const lab = m.lab;
      if (state.area && !lab.locations.some((l) => l.area === state.area)) return false;
      if (state.openNow) {
        const open = lab.locations.some(
          (l) => l.hours != null && isOpenNow(l.hours, now, city.timezone) === true,
        );
        if (!open) return false;
      }
      if (state.turnaround) {
        const rank = m.turnaround != null ? TURNAROUND_RANK[m.turnaround] : undefined;
        if (rank === undefined || rank > TURNAROUND_RANK[state.turnaround]) return false;
      }
      if (state.delivery.length && !state.delivery.some((d) => lab.delivery.includes(d as never)))
        return false;
      if (state.depth) {
        const level = m.scan?.resolution?.depth_level;
        if (level == null) return false;
        if (state.depth === "tiff" && level < 1) return false;
        if (state.depth === "16" && level < 2) return false;
      }
      if (
        state.specialties.length &&
        !state.specialties.every((chip) => hasSpecialty(lab, chip, equipmentCategories))
      )
        return false;
      return true;
    });
    const sortValue = (m: JobMatch): number => {
      if (state.sort === "distance" && userPos) {
        const located = m.lab.locations.filter((l) => l.lat != null && l.lng != null);
        if (located.length) {
          const rad = Math.PI / 180;
          const km = (loc: (typeof located)[number]) => {
            const dLat = (loc.lat! - userPos.lat) * rad;
            const dLng = (loc.lng! - userPos.lng) * rad;
            const s =
              Math.sin(dLat / 2) ** 2 +
              Math.cos(userPos.lat * rad) * Math.cos(loc.lat! * rad) * Math.sin(dLng / 2) ** 2;
            return 6371 * 2 * Math.asin(Math.sqrt(s));
          };
          // Nearest address wins for labs with several locations.
          return Math.min(...located.map(km));
        }
        return Number.POSITIVE_INFINITY;
      }
      if (state.sort === "per-mp") {
        if (m.scan) {
          // the scan part of the total; a bundle without a separate dev
          // price falls back to the bundle total
          const perMp = pricePerMp(
            m.scan.scanPart ?? m.total ?? Number.POSITIVE_INFINITY,
            m.scan.resolution,
          );
          if (perMp != null) return perMp;
        }
        return Number.POSITIVE_INFINITY;
      }
      return m.total ?? Number.POSITIVE_INFINITY;
    };
    const sorted = (matches: JobMatch[]): JobMatch[] =>
      [...matches].sort((a, b) => sortValue(a) - sortValue(b) || a.lab.name.localeCompare(b.lab.name));
    const keeps: JobMatch[] = [];
    const less: JobMatch[] = [];
    const plain: JobMatch[] = [];
    if (is120DetailJob) {
      for (const r of filtered) {
        if (r.strict && r.strict.canDo) keeps.push(r.strict);
        else less.push(r.match);
      }
    } else {
      plain.push(...filtered.map(displayed));
    }
    // "Size not published" (plan 2.1): a lab whose scans for the job all
    // have unknown size is never hidden, for any scan use except
    // *Cheapest scan, any size* (where it is a normal result).
    const unsized: JobMatch[] = [];
    if (state.job.scan !== "none" && state.job.scan !== "cheapest") {
      for (const r of results) {
        if (r.match.canDo) continue;
        const candidates = scanCandidates(
          r.lab,
          state.job.format,
          state.job.process,
          state.job.frameSize,
        );
        if (candidates.length && candidates.every((q) => q.resolution?.mp == null)) {
          unsized.push(matchJob(r.lab, { ...state.job, scan: "cheapest" }));
        }
      }
    }
    const unsizedSlugs = new Set(unsized.map((m) => m.lab.slug));
    // Full detail via specialty scan (plan 2.1): labs that can't do the
    // job with a per-roll scan but reach Full detail with a per-frame
    // specialty scan. Flagged below the results, not counted as matches.
    // They CAN do the job, so they show even with "hide labs that can't
    // do it" on (the default) — hiding them would hide the answer.
    const canNotRoll =
      state.job.scan === "full-detail"
        ? results.filter((r) => !r.match.canDo && !unsizedSlugs.has(r.lab.slug))
        : [];
    const specialtyFlags = canNotRoll.flatMap((r) => {
      const special = specialtyFullDetail(r.lab, state.job.format, state.job.frameSize);
      return special
        ? [{
            slug: r.lab.slug,
            name: r.lab.name,
            area: r.lab.locations[0]?.area ?? "",
            ...special,
          }]
        : [];
    });
    const flaggedSlugs = new Set(specialtyFlags.map((f) => f.slug));
    const offMatches = state.hideOff
      ? []
      : canNotRoll.filter((r) => !flaggedSlugs.has(r.lab.slug)).map((r) => r.match);
    return {
      keeps: sorted(keeps),
      less: sorted(less),
      plain: sorted(plain),
      unsized,
      offMatches,
      specialtyFlags,
    };
  }, [data, state, userPos, now, city.timezone, equipmentCategories, is120DetailJob]);

  const shown = useMemo(
    () => [...keeps, ...(state.detailOnly ? [] : less), ...plain],
    [keeps, less, plain, state.detailOnly],
  );

  const selectLab = (slug: string) => {
    setSelected(slug);
    document.getElementById(`lab-${slug}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  const set = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));
  const setJob = (patch: Partial<Job>) => setState((s) => ({ ...s, job: { ...s.job, ...patch } }));

  const markers: MarkerLab[] = [
    // "Size not published" labs plot with a dash: their cheapest total
    // would imply a scan size the lab never published.
    ...shown.map((m) => ({ match: m, total: m.total })),
    ...unsized.map((m) => ({ match: m, total: null })),
  ]
    .flatMap(({ match: m, total }) =>
      m.lab.locations
        .filter((l) => l.lat != null && l.lng != null)
        .map((l) => ({
          slug: m.lab.slug,
          name: m.lab.name,
          lat: l.lat as number,
          lng: l.lng as number,
          total,
          kind: m.kind,
          specialty: hasSpecialty(m.lab, "drum", equipmentCategories) || hasSpecialty(m.lab, "virtual-drum", equipmentCategories),
          area: l.area,
        })),
    )
    // One marker per located address: a two-location lab gets both pins.
  // Flagged labs (full detail via specialty scan) get their own marker
  // style: the per-frame price, not a comparison total. One per lab,
  // first located address.
  if (specialtyFlags.length) {
    const base = markers;
    for (const f of specialtyFlags) {
      const lab = data.labs.find((l) => l.slug === f.slug);
      const loc = lab?.locations.find((l) => l.lat != null && l.lng != null);
      if (loc) {
        base.push({
          slug: f.slug,
          name: f.name,
          lat: loc.lat as number,
          lng: loc.lng as number,
          total: f.price,
          kind: f.kind,
          specialty: false,
          perFrame: true,
          area: loc.area,
        });
      }
    }
  }

  const jobSummary = [
    state.job.format,
    state.job.frameSize ?? null,
    PROCESSES.find((p) => p.value === state.job.process)?.label,
    state.job.scan === "none"
      ? "develop only"
      : state.job.scan === "cheapest"
        ? "cheapest scan, any size"
        : state.job.scan === "online"
          ? "posting online"
          : state.job.scan === "full-detail"
            ? "full detail"
            : state.job.scan === "biggest"
              ? "biggest scan"
              : `prints up to ${state.job.scan.slice("prints-".length).replace("x", "×")}`,
  ]
    .filter(Boolean)
    .join(" · ");

  const printSize = state.job.scan.startsWith("prints-")
    ? state.job.scan.slice("prints-".length)
    : "";

  return (
    <div class="finder">
      <div class="page">
        <h1 class="finder-title">What does your roll cost?</h1>
        {data.guide.finder_line ? (
          <p class="meta finder-line">
            {data.guide.finder_line}{" "}
            <a href="/guides/scans/">How we compare scans →</a>
          </p>
        ) : null}

        <button
          class="job-summary btn"
          aria-expanded={pickerOpen}
          onClick={() => setPickerOpen(!pickerOpen)}
        >
          <span class="mono">{jobSummary}</span>
          <span class="change-link">Change</span>
        </button>

        <div class={`picker${pickerOpen ? " open" : ""}`}>
          <div class="picker-groups">
            <div class="picker-group">
              <span class="picker-label">Film</span>
              <div class="segmented" role="group" aria-label="Film format">
                <button aria-pressed={state.job.format === "35mm"} onClick={() => setJob({ format: "35mm", frameSize: null })}>
                  35mm
                </button>
                <button aria-pressed={state.job.format === "120"} onClick={() => setJob({ format: "120" })}>
                  120
                </button>
              </div>
              {state.job.format === "120" ? (
                <div class="segmented" role="group" aria-label="Frame size">
                  <button aria-pressed={state.job.frameSize === null} onClick={() => setJob({ frameSize: null })}>
                    any
                  </button>
                  {FRAME_SIZES.map((fs) => (
                    <button key={fs} aria-pressed={state.job.frameSize === fs} onClick={() => setJob({ frameSize: fs })}>
                      {fs}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
            <div class="picker-group">
              <span class="picker-label">Process</span>
              <div class="segmented" role="group" aria-label="Process">
                {PROCESSES.map((p) => (
                  <button key={p.value} aria-pressed={state.job.process === p.value} onClick={() => setJob({ process: p.value })}>
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
            <div class="picker-group">
              <span class="picker-label">What&rsquo;s it for?</span>
              <div class="segmented" role="group" aria-label="What the scan is for">
                {USE_CHOICES.map((s) => (
                  <button key={s.value} aria-pressed={state.job.scan === s.value} onClick={() => setJob({ scan: s.value })}>
                    {s.label}
                  </button>
                ))}
              </div>
              <label class="select-label">
                <span class="picker-label">Prints up to</span>
                <select
                  class="select"
                  value={printSize}
                  onChange={(e) => {
                    const v = (e.target as HTMLSelectElement).value;
                    setJob({ scan: v ? (`prints-${v}` as ScanChoice) : "online" });
                  }}
                >
                  <option value="">—</option>
                  {PRINT_SIZES.map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div class="picker-group">
              <label class="picker-label" for="sort">
                Sort
              </label>
              <select id="sort" class="select" value={state.sort} onChange={(e) => set({ sort: (e.target as HTMLSelectElement).value as State["sort"] })}>
                <option value="total">Total price</option>
                <option value="per-mp">Price per megapixel</option>
                <option value="distance">Distance</option>
              </select>
            </div>
          </div>

          <div class="filter-row" role="group" aria-label="Filters">
            <label class="select-label">
              <span class="picker-label">{city.area_label}</span>
              <select class="select" value={state.area ?? ""} onChange={(e) => set({ area: (e.target as HTMLSelectElement).value || null })}>
                <option value="">any</option>
                {city.areas.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </label>
            <button class="chip" aria-pressed={state.openNow} onClick={() => set({ openNow: !state.openNow })}>
              Open now
            </button>
            <button
              class="chip"
              aria-pressed={state.depth === "tiff"}
              onClick={() => set({ depth: state.depth === "tiff" ? null : "tiff" })}
            >
              TIFF or better
            </button>
            <button
              class="chip"
              aria-pressed={state.depth === "16"}
              onClick={() => set({ depth: state.depth === "16" ? null : "16" })}
            >
              16-bit only
            </button>
            {is120DetailJob ? (
              <button
                class="chip"
                aria-pressed={state.detailOnly}
                onClick={() => set({ detailOnly: !state.detailOnly })}
              >
                Keeps 120&rsquo;s extra detail only
              </button>
            ) : null}
            <label class="select-label">
              <span class="picker-label">Turnaround</span>
              <select class="select" value={state.turnaround ?? ""} onChange={(e) => set({ turnaround: (e.target as HTMLSelectElement).value || null })}>
                <option value="">any</option>
                <option value="same-day">same-day</option>
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={`${n}d`}>
                    ≤ {n} day{n > 1 ? "s" : ""}
                  </option>
                ))}
              </select>
            </label>
            {Object.keys(DELIVERY_LABELS).map((d) => (
              <button
                key={d}
                class="chip"
                aria-pressed={state.delivery.includes(d)}
                onClick={() =>
                  set({
                    delivery: state.delivery.includes(d)
                      ? state.delivery.filter((x) => x !== d)
                      : [...state.delivery, d],
                  })
                }
              >
                {DELIVERY_LABELS[d]}
              </button>
            ))}
            {SPECIALTY_CHIPS.map((chip) => (
              <button
                key={chip.value}
                class="chip"
                aria-pressed={state.specialties.includes(chip.value)}
                onClick={() =>
                  set({
                    specialties: state.specialties.includes(chip.value)
                      ? state.specialties.filter((x) => x !== chip.value)
                      : [...state.specialties, chip.value],
                  })
                }
              >
                ◆ {chip.label}
              </button>
            ))}
            <button class="chip" aria-pressed={!state.hideOff} onClick={() => set({ hideOff: !state.hideOff })}>
              Show labs that can't do it
            </button>
          </div>
        </div>

        {geoNote ? <p class="meta geo-note">{geoNote}</p> : null}

        <div class="result-bar">
          <p class="result-count" aria-live="polite">
            {shown.length} labs can do this job
            {!state.hideOff && offMatches.length
              ? ` · ${offMatches.length} can't`
              : ""}
          </p>
          <div class="segmented view-switch" role="group" aria-label="View">
            {(["list", "map", "table"] as const).map((v) => (
              <button key={v} aria-pressed={state.view === v} onClick={() => set({ view: v })}>
                {v[0].toUpperCase() + v.slice(1)}
              </button>
            ))}
          </div>
        </div>
        {state.job.scan === "online" ? (
          <p class="meta">
            Any scan that reaches the online level is enough for social media and
            screens.
          </p>
        ) : null}

        <div class={`finder-grid view-${state.view}`}>
          <div class="finder-list" role={state.view === "list" ? undefined : "none"}>
            {state.view === "table" ? (
              <TableView matches={shown} city={city} flags={specialtyFlags} pins={pins} onPin={togglePin} />
            ) : (
              <>
                {keeps.length ? (
                  <section>
                    <h2 class="group-heading">
                      Keeps 120&rsquo;s extra detail{" "}
                      <span class="meta">({keeps.length} labs)</span>
                    </h2>
                    {keeps.map((m, i) => (
                      <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item">
                        <LabCard
                          match={m}
                          job={state.job}
                          city={city}
                          now={now}
                          position={i + 1}
                          selected={selected === m.lab.slug}
                          userPos={userPos}
                          pinned={pins.includes(m.lab.slug)}
                          pinFull={pins.length >= MAX_LABS}
                          onPin={togglePin}
                        />
                      </div>
                    ))}
                  </section>
                ) : null}
                {less.length && !state.detailOnly ? (
                  <section>
                    <h2 class="group-heading">
                      Less detail than a 35mm scan{" "}
                      <span class="meta">({less.length} labs)</span>
                    </h2>
                    <p class="meta">
                      These scans hold less detail than a full 35mm scan of the same
                      roll, so you lose what 120 offers.{" "}
                      <a href="/guides/scans/120-detail/">Why →</a>
                    </p>
                    {less.map((m, i) => (
                      <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item">
                        <LabCard
                          match={m}
                          job={state.job}
                          city={city}
                          now={now}
                          position={i + 1}
                          selected={selected === m.lab.slug}
                          userPos={userPos}
                          pinned={pins.includes(m.lab.slug)}
                          pinFull={pins.length >= MAX_LABS}
                          onPin={togglePin}
                        />
                      </div>
                    ))}
                  </section>
                ) : null}
                {plain.map((m, i) => (
                  <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item">
                    <LabCard
                      match={m}
                      job={state.job}
                      city={city}
                      now={now}
                      position={i + 1}
                      selected={selected === m.lab.slug}
                      userPos={userPos}
                      pinned={pins.includes(m.lab.slug)}
                      pinFull={pins.length >= MAX_LABS}
                      onPin={togglePin}
                    />
                  </div>
                ))}
                {unsized.length ? (
                  <section>
                    <h2 class="group-heading">
                      Size not published <span class="meta">({unsized.length} labs)</span>
                    </h2>
                    <p class="meta">
                      This lab doesn&rsquo;t publish scan sizes, so we can&rsquo;t say
                      if it&rsquo;s enough.{" "}
                      {city.form ? (
                        <a href={`https://tally.so/r/${city.form.tally_id}`}>
                          Report outdated info or send a sample scan
                        </a>
                      ) : null}
                    </p>
                    {unsized.map((m, i) => (
                    <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item">
                      <LabCard
                        match={m}
                        job={{ ...state.job, scan: "cheapest" }}
                        city={city}
                        now={now}
                        position={i + 1}
                        selected={selected === m.lab.slug}
                        userPos={userPos}
                        pinned={pins.includes(m.lab.slug)}
                        pinFull={pins.length >= MAX_LABS}
                        onPin={togglePin}
                      />
                    </div>
                    ))}
                  </section>
                ) : null}
                {!state.hideOff &&
                  offMatches.map((m) => (
                  <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item off">
                    <LabCard
                      match={m}
                      job={state.job}
                      city={city}
                      now={now}
                      position={0}
                      selected={selected === m.lab.slug}
                      userPos={userPos}
                      off
                      pinned={pins.includes(m.lab.slug)}
                      pinFull={pins.length >= MAX_LABS}
                      onPin={togglePin}
                    />
                  </div>
                  ))}
                {specialtyFlags.length ? (
                  <section>
                    <h2 class="group-heading">
                      Full detail via specialty scan{" "}
                      <span class="meta">({specialtyFlags.length} labs)</span>
                    </h2>
                    <p class="meta">
                      These labs reach full detail only with a scan priced per frame, so
                      they sit outside the per-roll comparison above.{" "}
                      <a href="/guides/scans/120-detail/">Why →</a>
                    </p>
                    {specialtyFlags.map((f) => (
                      <div id={`lab-${f.slug}`} key={f.slug} class="list-item off">
                        <article class="frame lab-frame off">
                          <div class="frame-edge" aria-hidden="true">
                            <span>▸ ··</span>
                            <span>{f.area}</span>
                          </div>
                          <div class="frame-inner">
                            <p>
                              <a class="lab-card-link" href={`/labs/${f.slug}/`}>
                                {f.name}
                              </a>
                              <span class="meta">
                                {" "}
                                · {f.label} ·{" "}
                                {priceText(f.price, f.kind, city.locale, city.currency)}/frame
                              </span>
                            </p>
                          </div>
                        </article>
                      </div>
                    ))}
                  </section>
                ) : null}
                {!shown.length && !unsized.length && !offMatches.length ? (
                  <p class="meta">No lab can do this job. Loosen a filter or pick another use.</p>
                ) : null}
              </>
            )}
          </div>
          {state.view !== "table" ? (
            <div class="finder-map">
              <FinderMap
                city={city}
                markers={markers}
                locale={city.locale}
                currency={city.currency}
                selected={selected}
                onSelect={selectLab}
              />
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

interface SpecialtyFlag {
  slug: string;
  name: string;
  area: string;
  label: string;
  price: number;
  kind: "exact" | "from";
}

function TableView({
  matches,
  city,
  flags,
  pins,
  onPin,
}: {
  matches: JobMatch[];
  city: SiteData["city"];
  flags?: SpecialtyFlag[];
  pins: string[];
  onPin: (slug: string) => void;
}) {
  return (
    <div class="frame">
      <div class="frame-edge" aria-hidden="true">
        <span>▸ TABLE</span>
        <span>{matches.length} LABS</span>
      </div>
      <div class="frame-inner table-box">
        <table class="data">
          <thead>
            <tr>
              <th scope="col">Lab</th>
              <th scope="col">Compare</th>
              <th scope="col">{city.area_label}</th>
              <th scope="col" class="num">
                Developing
              </th>
              <th scope="col">Scan option</th>
              <th scope="col" class="num">
                Total
              </th>
              <th scope="col">Last checked</th>
            </tr>
          </thead>
          <tbody>
            {matches.map((m) => (
              <tr key={m.lab.slug}>
                <td>
                  <a href={`/labs/${m.lab.slug}/`}>{m.lab.name}</a>
                </td>
                <td>
                  <span class="pin-row">
                    <button
                      class="chip pin-chip"
                      aria-pressed={pins.includes(m.lab.slug)}
                      disabled={!pins.includes(m.lab.slug) && pins.length >= MAX_LABS}
                      onClick={() => onPin(m.lab.slug)}
                    >
                      {pins.includes(m.lab.slug) ? "✓" : "+"} Compare
                    </button>
                    {!pins.includes(m.lab.slug) && pins.length >= MAX_LABS ? (
                      <span class="meta">4 pinned</span>
                    ) : null}
                  </span>
                </td>
                <td>{m.lab.locations[0]?.area}</td>
                <td class="num">
                  {m.dev != null ? priceText(m.dev, m.devKind, city.locale, city.currency) : "—"}
                </td>
                <td>
                  {m.scan ? (
                    <>
                      {m.scan.scan.label}
                      {m.scan.resolution?.online != null ? (
                        <span class="meta"> · {resolutionLabel(m.scan.resolution)}</span>
                      ) : (
                        <span class="meta"> · size not published</span>
                      )}
                    </>
                  ) : (
                    <span class="meta">develop only</span>
                  )}
                </td>
                <td class="num">
                  {m.total != null ? (
                    <>
                      {priceText(m.total, m.kind, city.locale, city.currency)}
                      {m.devUnknown ? <span class="meta"> · may exclude developing</span> : null}
                    </>
                  ) : (
                    "—"
                  )}
                </td>
                <td class="meta">{lastVerified(m.lab) ? dateText(lastVerified(m.lab)!, city.locale) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {flags?.length ? (
        <div class="frame-inner table-box">
          <p class="meta">
            Full detail via specialty scan — priced per frame, outside the comparison
            above. <a href="/guides/scans/120-detail/">Why →</a>
          </p>
          <table class="data">
            <thead>
              <tr>
                <th scope="col">Lab</th>
                <th scope="col">{city.area_label}</th>
                <th scope="col">Specialty scan</th>
                <th scope="col" class="num">
                  Per frame
                </th>
              </tr>
            </thead>
            <tbody>
              {flags.map((f) => (
                <tr key={f.slug}>
                  <td>
                    <a href={`/labs/${f.slug}/`}>{f.name}</a>
                  </td>
                  <td>{f.area}</td>
                  <td>{f.label}</td>
                  <td class="num">{priceText(f.price, f.kind, city.locale, city.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
