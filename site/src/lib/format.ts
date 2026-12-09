// Formatting helpers: money, dates, ages, phone, distances.
import type { PriceKind } from "./types";

export function money(amount: number, locale: string, currency: string): string {
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(amount);
}

/** "$18" or "from $8" — "from" only when the lab publishes a minimum (plan 2.2). */
export function priceText(
  amount: number,
  kind: PriceKind,
  locale: string,
  currency: string,
): string {
  return kind === "from" ? `from ${money(amount, locale, currency)}` : money(amount, locale, currency);
}

/** "$15–22" for a variant price range (plan 2.2). */
export function priceRangeText(min: number, max: number, locale: string, currency: string): string {
  if (min === max) return money(min, locale, currency);
  return `${money(min, locale, currency)}–${money(max, locale, currency)}`;
}

export function dateText(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${iso}T00:00:00Z`));
}

export function monthYear(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, { month: "short", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T00:00:00Z`),
  );
}

const DAY = 86_400_000;

/** "checked N ago" text (plan 4.3). */
export function ageText(iso: string, now: Date): string {
  const days = Math.floor((now.getTime() - new Date(`${iso}T00:00:00Z`).getTime()) / DAY);
  if (days <= 0) return "checked today";
  if (days === 1) return "checked yesterday";
  if (days < 60) return `checked ${days} days ago`;
  const months = Math.round(days / 30.44);
  if (months < 24) return `checked ${months} mo ago`;
  const years = Math.round(months / 12);
  return `checked ${years} yr ago`;
}

/** Freshness class: fresh < 6 months, stale >= 12 months (plan 4.3). */
export function freshness(iso: string, now: Date): "fresh" | "mid" | "stale" {
  const age = now.getTime() - new Date(`${iso}T00:00:00Z`).getTime();
  if (age < 183 * DAY) return "fresh";
  if (age >= 365 * DAY) return "stale";
  return "mid";
}

/** Local phone display; NANP gets (718) 555-0100, others stay E.164. */
export function phoneText(e164: string, region: string): string {
  if (region === "US" && e164.startsWith("+1") && e164.length === 12) {
    const n = e164.slice(2);
    return `(${n.slice(0, 3)}) ${n.slice(3, 6)}-${n.slice(6)}`;
  }
  return e164;
}

/** Great-circle distance in km. */
export function distanceKm(
  a: { lat: number; lng: number },
  b: { lat: number; lng: number },
): number {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLng = (b.lng - a.lng) * rad;
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(s));
}

export function distanceText(km: number, locale: string): string {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(km);
}
