// Compare labs island (plan 2.5): 2–4 pinned labs side by side. Pinned
// labs and the job live in the URL (the finder's job params, so links
// round-trip); a localStorage mirror feeds the finder's "+ Compare"
// buttons. Without JavaScript the page shows the pick-a-lab lead only —
// the comparison table needs JS.
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import {
  MAX_LABS,
  buildCompareRows,
  parseCompareState,
  stateToQuery,
  writePins,
  type CompareState,
} from "../lib/compare";
import type { Job } from "../lib/derive";
import { FRAME_SIZES, PRINT_SIZES, PROCESSES, USE_CHOICES } from "../lib/jobChoices";
import type { SiteData } from "../lib/types";
import "./compare.css";

// Defaults for SSR; the real URL state is parsed after mount (same
// pattern as the finder — hydration does not patch attributes).
const DEFAULT_STATE: CompareState = {
  labs: [],
  job: { format: "35mm", frameSize: null, process: "c41", scan: "online" },
};

export default function Compare({ data }: { data: SiteData }) {
  const [state, setState] = useState<CompareState>(DEFAULT_STATE);
  const synced = useRef(false);
  const now = useMemo(() => new Date(), []);
  const { city } = data;

  // Read the shared URL once the island is live.
  useEffect(() => {
    setState(parseCompareState(window.location.search));
  }, []);

  useEffect(() => {
    if (!synced.current) {
      synced.current = true; // don't clobber the URL the user arrived with
      return;
    }
    window.history.replaceState(null, "", `?${stateToQuery(state)}`);
  }, [state]);

  // The finder's pin buttons read this mirror.
  useEffect(() => {
    writePins(state.labs);
  }, [state.labs]);

  const equipmentById = useMemo(
    () => new Map(data.equipment.map((e) => [e.id, e.name])),
    [data.equipment],
  );
  const bySlug = useMemo(() => new Map(data.labs.map((l) => [l.slug, l])), [data.labs]);
  const labs = state.labs.flatMap((s) => {
    const lab = bySlug.get(s);
    return lab ? [lab] : [];
  });
  const compare = labs.length ? buildCompareRows(labs, state.job, city, now, equipmentById) : null;

  const setJob = (patch: Partial<Job>) => setState((s) => ({ ...s, job: { ...s.job, ...patch } }));
  const removeLab = (slug: string) => setState((s) => ({ ...s, labs: s.labs.filter((x) => x !== slug) }));
  const addLab = (slug: string) => {
    if (!slug) return;
    setState((s) => (s.labs.includes(slug) ? s : { ...s, labs: [...s.labs, slug] }));
  };
  const printSize = state.job.scan.startsWith("prints-")
    ? state.job.scan.slice("prints-".length)
    : "";

  if (labs.length < 2 || !compare) {
    return (
      <div class="page compare-page">
        <h1 class="finder-title">Compare labs</h1>
        <p class="compare-lead">
          Compare up to {MAX_LABS} labs side by side, job by job. Open the{" "}
          <a href="/">lab finder</a> or any lab below and press its{" "}
          <strong>+ Compare</strong> button — the labs you pick are kept in this
          page&rsquo;s address, so a comparison can be shared. The comparison
          table needs JavaScript; the list of labs below works without it.
        </p>
        <ul class="compare-pick">
          {data.labs.map((lab) => (
            <li key={lab.slug}>
              <a href={`/labs/${lab.slug}/`}>{lab.name}</a>
              {lab.locations[0]?.area ? (
                <span class="meta"> · {lab.locations[0].area}</span>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div class="page compare-page">
      <h1 class="finder-title">Compare labs</h1>

      <div class="picker">
        <div class="picker-groups">
          <div class="picker-group">
            <span class="picker-label">Film</span>
            <div class="segmented" role="group" aria-label="Film format">
              <button
                aria-pressed={state.job.format === "35mm"}
                onClick={() => setJob({ format: "35mm", frameSize: null })}
              >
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
                  <button
                    key={fs}
                    aria-pressed={state.job.frameSize === fs}
                    onClick={() => setJob({ frameSize: fs })}
                  >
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
                <button
                  key={p.value}
                  aria-pressed={state.job.process === p.value}
                  onClick={() => setJob({ process: p.value })}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
          <div class="picker-group">
            <span class="picker-label">What&rsquo;s it for?</span>
            <div class="segmented" role="group" aria-label="What the scan is for">
              {USE_CHOICES.map((s) => (
                <button
                  key={s.value}
                  aria-pressed={state.job.scan === s.value}
                  onClick={() => setJob({ scan: s.value })}
                >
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
                  setJob({ scan: v ? (`prints-${v}` as Job["scan"]) : "online" });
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
        </div>
      </div>

      <div class="compare-bar">
        <p class="result-count" aria-live="polite">
          {labs.length} of {MAX_LABS} labs
        </p>
        {labs.length < MAX_LABS ? (
          <label class="select-label">
            <span class="picker-label">Add a lab</span>
            <select
              class="select"
              value=""
              onChange={(e) => addLab((e.target as HTMLSelectElement).value)}
            >
              <option value="">—</option>
              {data.labs
                .filter((l) => !state.labs.includes(l.slug))
                .map((l) => (
                  <option key={l.slug} value={l.slug}>
                    {l.name}
                  </option>
                ))}
            </select>
          </label>
        ) : (
          <p class="meta">{MAX_LABS} labs pinned — remove one to add another</p>
        )}
      </div>

      <div class="frame">
        <div class="frame-edge" aria-hidden="true">
          <span>▸ COMPARE</span>
          <span>{labs.length} LABS</span>
        </div>
        <div class="frame-inner compare-box">
          <table class="data compare-table">
            <thead>
              <tr>
                <th scope="col" class="row-head">
                  <span class="sr-only">Row</span>
                </th>
                {labs.map((lab) => (
                  <th scope="col" key={lab.slug}>
                    <span class="compare-lab-head">
                      <a href={`/labs/${lab.slug}/`}>{lab.name}</a>
                      <button
                        class="remove-lab"
                        aria-label={`Remove ${lab.name}`}
                        onClick={() => removeLab(lab.slug)}
                      >
                        ✕
                      </button>
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {compare.priceRows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {row.cells.map((c, i) => (
                    <td key={i} class={row.lowest?.[i] ? "cell-lowest" : undefined}>
                      {c ? (
                        <>
                          <span class="mono">{c.text}</span>
                          {c.note ? <span class="meta"> · {c.note}</span> : null}
                          {row.lowest?.[i] ? <span class="lowest-tag">lowest</span> : null}
                        </>
                      ) : null}
                    </td>
                  ))}
                </tr>
              ))}
              {compare.otherRows.length ? (
                <tr class="compare-section">
                  <th colSpan={labs.length + 1} scope="colgroup">
                    Other scan options at this lab
                  </th>
                </tr>
              ) : null}
              {compare.otherRows.map((row, i) => (
                <tr key={`other-${i}`}>
                  <th scope="row">{row.label}</th>
                  {row.cells.map((c, j) => (
                    <td key={j}>{c ? <span class="mono">{c.text}</span> : null}</td>
                  ))}
                </tr>
              ))}
              <tr class="compare-section">
                <th colSpan={labs.length + 1} scope="colgroup">
                  About the lab
                </th>
              </tr>
              {compare.infoRows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {row.cells.map((c, i) => (
                    <td key={i}>
                      {c ? (
                        <>
                          {c.text}
                          {c.note ? <span class="meta"> · {c.note}</span> : null}
                        </>
                      ) : null}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
