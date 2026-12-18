// Lab frame card in the finder list (plan 4.3): one link to the lab page.
import type { JobMatch } from "../lib/derive";
import { classMarker, lastVerified, publishedText, resolutionSpecFor } from "../lib/derive";
import { ageText, distanceKm, distanceText, freshness, money, priceText } from "../lib/format";
import { turnaroundText } from "../lib/jobChoices";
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
  pinned?: boolean; // pinned on /compare (plan 2.5)
  pinFull?: boolean; // 4 labs already pinned
  onPin?: (slug: string) => void;
}

export default function LabCard({
  match,
  job,
  city,
  now,
  position,
  selected,
  userPos,
  off,
  pinned,
  pinFull,
  onPin,
}: Props) {
  const { lab } = match;
  const scan = match.scan?.scan ?? null;
  const pos = position > 0 ? String(position).padStart(2, "0") : "··";
  const verified = lastVerified(lab);
  const area = lab.locations[0]?.area ?? "";
  // Distance is to the nearest geocoded address (labs with two
  // storefronts: the customer walks to the closer one).
  const nearestKm =
    userPos && lab.locations.some((l) => l.lat != null && l.lng != null)
      ? Math.min(
          ...lab.locations
            .filter((l) => l.lat != null && l.lng != null)
            .map((l) => distanceKm(userPos, { lat: l.lat as number, lng: l.lng as number })),
        )
      : null;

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
              {lab.locations.map((l) => (
                <p class="meta">{l.address}</p>
              ))}
            </div>
            <div class="lab-card-price">
              {off ? (
                <span class="badge badge-closed">Can't do this job</span>
              ) : (
                <>
                  <span class="price total">
                    {total}
                    {match.devUnknown ? <span class="meta"> · may exclude developing</span> : null}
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
              <a class="mono size-marker" href={marker.href}>
                {marker.text}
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
            {nearestKm != null ? (
              <span class="mono">{distanceText(nearestKm, city.locale)} km</span>
            ) : null}
            {verified ? (
              <span class={`checked ${freshness(verified, now)}`}>{ageText(verified, now)}</span>
            ) : null}
          </div>
        </a>
        {onPin ? (
          <p class="pin-row">
            <button
              class="chip pin-chip"
              aria-pressed={pinned}
              disabled={pinFull && !pinned}
              onClick={() => onPin(lab.slug)}
            >
              {pinned ? "✓ Compare" : "+ Compare"}
            </button>
            {pinFull && !pinned ? <span class="meta">4 labs pinned</span> : null}
          </p>
        ) : null}
      </div>
    </article>
  );
}

