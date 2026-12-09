// "Open now" for the opening_hours subset labs use (plan 2.1, 7.1).
// Same grammar as src/filmlabs/opening_hours.py: day selectors with
// ranges, timeslots (may cross midnight), "off"/"closed". Returns null
// when the string cannot be parsed so callers can hide the badge.

const DAYS = ["mo", "tu", "we", "th", "fr", "sa", "su"] as const;
type Day = (typeof DAYS)[number];

interface Slot {
  start: number; // minutes from midnight
  end: number;
}

interface Rule {
  days: Day[];
  slots: Slot[]; // empty for "off"
}

const SLOT_RE = /^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$/;

function parseHours(hours: string): Rule[] | null {
  const rules: Rule[] = [];
  for (const raw of hours.split(";")) {
    const rule = raw.trim();
    if (!rule) continue;
    const match = rule.match(
      /^((?:(?:mo|tu|we|th|fr|sa|su)(?:-(?:mo|tu|we|th|fr|sa|su))?,?\s*)+)(.*)$/i,
    );
    if (!match) return null;
    const days: Day[] = [];
    for (const part of match[1].split(",")) {
      const token = part.trim().toLowerCase();
      if (!token) continue;
      const [start, end] = token.split("-");
      if (end) {
        const i = DAYS.indexOf(start as Day);
        const j = DAYS.indexOf(end as Day);
        if (i < 0 || j < 0) return null;
        for (let k = i; ; k = (k + 1) % 7) {
          days.push(DAYS[k]);
          if (k === j) break;
        }
      } else {
        if (!DAYS.includes(start as Day)) return null;
        days.push(start as Day);
      }
    }
    const times = match[2].trim().toLowerCase();
    if (!days.length) return null;
    if (times === "off" || times === "closed" || times === "") {
      rules.push({ days, slots: [] });
      continue;
    }
    const slots: Slot[] = [];
    for (const slot of times.split(",")) {
      const m = slot.trim().match(SLOT_RE);
      if (!m) return null;
      const [h1, m1, h2, m2] = m.slice(1).map(Number);
      if (h1 > 47 || h2 > 47 || m1 > 59 || m2 > 59) return null;
      slots.push({ start: h1 * 60 + m1, end: h2 * 60 + m2 });
    }
    rules.push({ days, slots });
  }
  return rules;
}

/** Minutes past midnight and weekday index (0 = Monday) in a timezone. */
function localNow(date: Date, timezone: string): { minutes: number; day: Day } | null {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: timezone,
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(date);
    const get = (type: string) => parts.find((p) => p.type === type)?.value;
    const weekday = get("weekday")?.toLowerCase();
    const hour = Number(get("hour"));
    const minute = Number(get("minute"));
    if (!weekday || Number.isNaN(hour) || Number.isNaN(minute)) return null;
    const day = ({ mon: "mo", tue: "tu", wed: "we", thu: "th", fri: "fr", sat: "sa", sun: "su" })[
      weekday.slice(0, 3)
    ] as Day;
    return { minutes: (hour % 24) * 60 + minute, day };
  } catch {
    return null;
  }
}

/** Rows for the lab page hours table: grouped days with their times. */
export function hoursRows(hours: string): { days: string; times: string }[] | null {
  const rules = parseHours(hours);
  if (!rules) return null;
  const capitalize = (d: string) => d[0].toUpperCase() + d.slice(1);
  return rules.map((rule) => {
    const dayNames = rule.days.map(capitalize);
    // Collapse runs of consecutive days back into ranges for display.
    const parts: string[] = [];
    let i = 0;
    while (i < dayNames.length) {
      let j = i;
      while (
        j + 1 < rule.days.length &&
        DAYS.indexOf(rule.days[j + 1]) === (DAYS.indexOf(rule.days[j]) + 1) % 7
      )
        j++;
      parts.push(j > i ? `${dayNames[i]}–${dayNames[j]}` : dayNames[i]);
      i = j + 1;
    }
    const times = rule.slots.length
      ? rule.slots.map((s) => `${fmt(s.start)}–${fmt(s.end)}`).join(", ")
      : "closed";
    return { days: parts.join(", "), times };
  });
}

function fmt(minutes: number): string {
  if (minutes === 1440) return "24:00";
  const h = Math.floor(minutes / 60) % 24;
  const m = minutes % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/** True when at least one location is open right now; null if unknown. */
export function isOpenNow(hours: string, date: Date, timezone: string): boolean | null {
  const rules = parseHours(hours);
  if (!rules) return null;
  const now = localNow(date, timezone);
  if (!now) return null;
  const openFor = (day: Day, minutes: number): boolean => {
    for (const rule of rules) {
      if (!rule.days.includes(day)) continue;
      for (const slot of rule.slots) {
        if (slot.end > slot.start) {
          if (slot.start <= minutes && minutes < slot.end) return true;
        } else if (minutes >= slot.start) {
          return true; // head of a slot crossing midnight; tail is yesterday's
        }
      }
    }
    return false;
  };
  if (openFor(now.day, now.minutes)) return true;
  // Yesterday's late-night slots may still cover the early morning.
  const yesterday = DAYS[(DAYS.indexOf(now.day) + 6) % 7];
  for (const rule of rules) {
    if (!rule.days.includes(yesterday)) continue;
    for (const slot of rule.slots) {
      if (slot.end <= slot.start && now.minutes < slot.end) return true;
    }
  }
  return false;
}
