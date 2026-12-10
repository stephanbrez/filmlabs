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
  type Job,
  type JobMatch,
  type ScanChoice,
} from "../lib/derive";
import { isOpenNow } from "../lib/hours";
import { dateText, priceText } from "../lib/format";
import LabCard from "./LabCard";
import FinderMap, { type MarkerLab } from "./FinderMap";
import "./finder.css";

const PROCESSES: { value: Process; label: string }[] = [
  { value: "c41", label: "C-41" },
  { value: "bw", label: "B&W" },
  { value: "e6", label: "E-6" },
];

const SCAN_CHOICES: { value: ScanChoice; label: string }[] = [
  { value: "none", label: "None" },
  { value: "online", label: "Online" },
  { value: "cheapest", label: "Cheapest, any size" },
  { value: "full-detail", label: "Full detail" },
  { value: "biggest", label: "Biggest" },
  { value: "prints-8x10", label: "Prints 8×10" },
];

const FRAME_SIZES = ["645", "6x6", "6x7", "6x9"] as const;

const TURNAROUND_RANK: Record<string, number> = {
  "same-day": 0,
  "1d": 1,
  "2d": 2,
  "3d": 3,
  "4d": 4,
  "5d": 5,
  "6d": 6,
  "7d": 7,
};

const DELIVERY_LABELS: Record<string, string> = {
  download: "Download",
  email: "Email",
  usb: "USB",
  cd: "CD",
  ftp: "FTP",
};

const SPECIALTY_CHIPS: { value: string; label: string }[] = [
  { value: "drum", label: "Drum" },
  { value: "virtual-drum", label: "Flextight/Imacon" },
  { value: "flatbed", label: "Flatbed" },
  { value: "rental", label: "Scanner rental" },
  { value: "sheet", label: "Develops sheet film" },
];

interface State {
  job: Job;
  sort: "total" | "per-mp" | "distance";
  depth: string | null; // "tiff" = TIFF or better, "16" = 16-bit only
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
    SCAN_CHOICES.some((c) => c.value === scanRaw) ? scanRaw : "online"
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

  const { shown, offMatches } = useMemo(() => {
    const matches = data.labs.map((lab) => matchJob(lab, state.job));
    const canDo = matches.filter((m) => m.canDo);
    const filtered = canDo.filter((m) => {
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
        const loc = m.lab.locations.find((l) => l.lat != null && l.lng != null);
        if (loc?.lat != null && loc.lng != null) {
          const rad = Math.PI / 180;
          const dLat = (loc.lat - userPos.lat) * rad;
          const dLng = (loc.lng - userPos.lng) * rad;
          const s =
            Math.sin(dLat / 2) ** 2 +
            Math.cos(userPos.lat * rad) * Math.cos(loc.lat * rad) * Math.sin(dLng / 2) ** 2;
          return 6371 * 2 * Math.asin(Math.sqrt(s));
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
    const shown = [...filtered].sort(
      (a, b) => sortValue(a) - sortValue(b) || a.lab.name.localeCompare(b.lab.name),
    );
    const offMatches = state.hideOff ? [] : matches.filter((m) => !m.canDo);
    return { matches, shown, offMatches };
  }, [data, state, userPos, now, city.timezone, equipmentCategories]);

  const selectLab = (slug: string) => {
    setSelected(slug);
    document.getElementById(`lab-${slug}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  const set = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));
  const setJob = (patch: Partial<Job>) => setState((s) => ({ ...s, job: { ...s.job, ...patch } }));

  const markers: MarkerLab[] = shown
    .flatMap((m) =>
      m.lab.locations
        .filter((l) => l.lat != null && l.lng != null)
        .map((l) => ({
          slug: m.lab.slug,
          name: m.lab.name,
          lat: l.lat as number,
          lng: l.lng as number,
          total: m.total,
          kind: m.kind,
          specialty: hasSpecialty(m.lab, "drum", equipmentCategories) || hasSpecialty(m.lab, "virtual-drum", equipmentCategories),
          area: l.area,
        })),
    )
    // One marker per lab: the first located address.
    .filter((m, i, all) => all.findIndex((x) => x.slug === m.slug) === i);

  const jobSummary = [
    state.job.format,
    state.job.frameSize ?? null,
    PROCESSES.find((p) => p.value === state.job.process)?.label,
    state.job.scan === "none"
      ? "no scan"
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
              <span class="picker-label">Scan</span>
              <div class="segmented" role="group" aria-label="Scan">
                {SCAN_CHOICES.map((s) => (
                  <button key={s.value} aria-pressed={state.job.scan === s.value} onClick={() => setJob({ scan: s.value })}>
                    {s.label}
                  </button>
                ))}
              </div>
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
            {shown.length + (state.hideOff ? 0 : offMatches.length)} labs
            {!state.hideOff && offMatches.length
              ? ` · ${offMatches.length} can't do this job`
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

        <div class={`finder-grid view-${state.view}`}>
          <div class="finder-list" role={state.view === "list" ? undefined : "none"}>
            {state.view === "table" ? (
              <TableView matches={shown} city={city} />
            ) : (
              <>
                {shown.map((m, i) => (
                  <div id={`lab-${m.lab.slug}`} key={m.lab.slug} class="list-item">
                    <LabCard
                      match={m}
                      job={state.job}
                      city={city}
                      now={now}
                      position={i + 1}
                      selected={selected === m.lab.slug}
                      userPos={userPos}
                    />
                  </div>
                ))}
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
                      />
                    </div>
                  ))}
                {!shown.length && !offMatches.length ? (
                  <p class="meta">No lab can do this job. Loosen a filter or pick another scan.</p>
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

function TableView({ matches, city }: { matches: JobMatch[]; city: SiteData["city"] }) {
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
                <td class="num" title={m.devUnknown ? "May exclude developing" : undefined}>
                  {m.total != null ? (
                    <>
                      {priceText(m.total, m.kind, city.locale, city.currency)}
                      {m.devUnknown ? <span aria-hidden="true"> ⓘ</span> : null}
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
    </div>
  );
}
