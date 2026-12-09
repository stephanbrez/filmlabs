// Lab frame card in the finder list (plan 4.3): one link to the lab page.
import type { JobMatch } from "../lib/derive";
import { classMarker, lastVerified, publishedText, resolutionSpecFor } from "../lib/derive";
import { ageText, distanceKm, distanceText, freshness, money, priceText } from "../lib/format";
import type { City } from "../lib/types";
import type { Job } from "../lib/derive";

interface Props {
  match: JobMatch;
  job: Job;
  city: City;
  now: Date;
  position: number; // 1-based list position for the edge print; 0 = can't do the job
  selected: boolean;
  userPos: { lat: number; lng: number } | null;
  off?: boolean;
}

export function turnaroundText(turnaround: string | null): string {
  if (!turnaround) return "turnaround —";
  return turnaround === "same-day" ? "same-day" : `${turnaround.slice(0, -1)}-day`;
}

export default function LabCard({ match, job, city, now, position, selected, userPos, off }: Props) {
  const { lab } = match;
  const scan = match.scan?.scan ?? null;
  const pos = position > 0 ? String(position).padStart(2, "0") : "··";
  const verified = lastVerified(lab);
  const area = lab.locations[0]?.area ?? "";

  let total: string;
  if (match.total == null) {
    total = "—";
  } else {
    total = priceText(match.total, match.kind, city.locale, city.currency);
  }

  // Breakdown (plan 4.3): "dev $7.99 + scan $10.99"; a bundle's scan
  // part is implied (plan 2.2) and marked with *.
  const breakdownParts: string[] = [];
  if (match.scan) {
    const s = match.scan;
    if (s.devPart != null) {
      breakdownParts.push(`dev ${money(s.devPart, city.locale, city.currency)}`);
    } else if (s.path !== "bundle") {
      breakdownParts.push("dev ?");
    }
    if (s.scanPart != null) {
      breakdownParts.push(`scan ${money(s.scanPart, city.locale, city.currency)}${s.implied ? "*" : ""}`);
    }
  }

  // Measures marker with its confidence and megapixels, the detail
  // level, and the file depth, per plan 2.1/2.2. The marker carries its
  // conversion ("Lab lists: ... -> MP") and links to the matching scan
  // guide page; the raw file size is not shown: compressed files make
  // it misleading (plan 6.5.2).
  const resolution = match.scan?.resolution ?? null;
  const marker = match.scan
    ? classMarker(match.scan.scan, job.format, job.frameSize)
    : null;
  const detail = resolution?.detail ?? null;
  const depth = resolution?.depth ?? null;
  const listed = match.scan
    ? publishedText(resolutionSpecFor(match.scan.scan, job.format, job.frameSize))
    : null;

  return (
    <article class={`frame lab-frame${selected ? " selected" : ""}${off ? " off" : ""}`} aria-current={selected ? "true" : undefined}>
      <div class="frame-edge" aria-hidden="true">
        <span>▸ {pos}</span>
        <span>{area}</span>
      </div>
      <div class="frame-inner lab-card">
        <a class="lab-card-link" href={`/labs/${lab.slug}/`}>
          <div class="lab-card-top">
            <div class="lab-card-name">
              <h2>{lab.name}</h2>
              <p class="meta">{lab.locations[0]?.address}</p>
            </div>
            <div class="lab-card-price">
              {off ? (
                <span class="badge badge-closed">Can't do this job</span>
              ) : (
                <>
                  <span
                    class="price total"
                    title={
                      match.devUnknown
                        ? "May exclude developing: the lab doesn't say whether the scan price includes it"
                        : match.total == null
                          ? "Total can't be computed from published prices"
                          : undefined
                    }
                  >
                    {total}
                    {match.devUnknown ? <span aria-hidden="true"> ⓘ</span> : null}
                    {match.devUnknown ? <span class="sr-only"> (may exclude developing)</span> : null}
                  </span>
                  {match.total != null && match.kind === "from" ? (
                    <span class="meta">lab publishes only a minimum</span>
                  ) : null}
                  {breakdownParts.length ? (
                    <span class="price breakdown mono">{breakdownParts.join(" + ")}</span>
                  ) : null}
                </>
              )}
            </div>
          </div>
          <div class="lab-card-bottom">
            {match.scan ? <span>{match.scan.scan.label}</span> : <span>develop only</span>}
            {match.scan ? <span class="meta-sep">·</span> : null}
            {marker?.text ? (
              <a class="mono size-marker" href={marker.href} title={marker.title ?? undefined}>
                {marker.text}
                <span aria-hidden="true"> ⓘ</span>
              </a>
            ) : match.scan ? (
              <span class="mono">
                {`Size not published${
                  listed ? ` (lab lists: ${listed})` : ""
                }`}
              </span>
            ) : null}
            {detail ? <span class="mono">{detail}</span> : null}
            {depth ? <span class="mono">{depth}</span> : null}
            <span class="meta-sep">·</span>
            <span>{turnaroundText(match.turnaround)}</span>
            {userPos && lab.locations[0]?.lat != null ? (
              <span class="mono">
                {distanceText(
                  distanceKm(userPos, { lat: lab.locations[0].lat!, lng: lab.locations[0].lng! }),
                  city.locale,
                )}{" "}
                km
              </span>
            ) : null}
            {verified ? (
              <span class={`checked ${freshness(verified, now)}`}>{ageText(verified, now)}</span>
            ) : null}
          </div>
        </a>
      </div>
    </article>
  );
}

