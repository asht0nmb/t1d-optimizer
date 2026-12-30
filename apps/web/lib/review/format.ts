import type { ReviewDay, ReviewWindow } from "@/lib/review/types";

/** "7:05 am". Whole days wrap, so 1440 reads as midnight. */
export function clock(minute: number): string {
  const m = ((Math.round(minute) % 1440) + 1440) % 1440;
  const h = Math.floor(m / 60);
  const mm = String(m % 60).padStart(2, "0");
  return `${h % 12 === 0 ? 12 : h % 12}:${mm} ${h < 12 ? "am" : "pm"}`;
}

/** Axis form: "6 am", "noon", "midnight". */
export function clockTick(minute: number): string {
  const h = Math.round(minute / 60) % 24;
  if (h === 0) return "midnight";
  if (h === 12) return "noon";
  return `${h % 12} ${h < 12 ? "am" : "pm"}`;
}

/** Dates are plain calendar days, so they are read and written as UTC. */
export function dayLabel(
  date: string,
  style: "short" | "long" | "weekday" = "short",
): string {
  const d = new Date(`${date}T00:00:00Z`);
  const options: Intl.DateTimeFormatOptions =
    style === "long"
      ? { weekday: "long", month: "long", day: "numeric", year: "numeric" }
      : style === "weekday"
        ? { weekday: "short", month: "short", day: "numeric" }
        : { month: "short", day: "numeric" };
  return new Intl.DateTimeFormat("en-US", { ...options, timeZone: "UTC" }).format(d);
}

export function duration(minutes: number): string {
  const m = Math.round(minutes);
  if (m < 60) return `${m} min`;
  const rest = m % 60;
  return rest === 0 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / 60)} h ${rest} min`;
}

/** Rounds, but shows 0% and 100% only when they are exact. */
export function pct(value: number): string {
  if (value > 0 && value < 0.1) return "<0.1%";
  if (value < 100 && value >= 99.5) return ">99%";
  return `${value.toFixed(value < 10 && value !== 0 ? 1 : 0)}%`;
}

export function fixed(value: number | null, digits: number, unit = ""): string {
  if (value === null) return "Not shown";
  const text = value.toFixed(digits);
  if (!unit) return text;
  return unit === "%" ? `${text}%` : `${text} ${unit}`;
}

export function windowOf(windows: ReviewWindow[], days: number): ReviewWindow {
  return windows.find((w) => w.days === days) ?? windows[windows.length - 1];
}

/** The longest period that can be compared with the one before it, or the longest. */
export function startingDays(windows: ReviewWindow[]): number {
  return ([...windows].reverse().find((w) => w.previous) ?? windows[windows.length - 1]).days;
}

const NAMES: Record<string, string> = {
  occlusion: "Occlusion alarm",
  battery_shutdown: "Battery shutdown",
  low_power: "Low battery alert",
  OcclusionAlarm: "Occlusion alarm",
  OcclusionAlarm2: "Occlusion alarm (type 2)",
  BatteryShutdownAlarm: "Battery shutdown",
  LowPowerAlert: "Low battery alert",
  cgm_high: "Sensor high alert",
  cgm_low: "Sensor low alert",
  cgm_urgent_low: "Sensor urgent low alert",
  cgm_out_of_range: "Sensor out of range",
  high_bg_alert: "Pump alert 50",
  low_bg_alert: "Pump alert 51",
};

/** Plain name for an alarm. Unmapped names keep their own words. */
export function alarmName(raw: string): string {
  if (NAMES[raw]) return NAMES[raw];
  const words = raw
    .replace(/([a-z])([A-Z0-9])/g, "$1 $2")
    .replace(/_/g, " ")
    .toLowerCase();
  return (words.charAt(0).toUpperCase() + words.slice(1)).replace(/\bcgm\b/i, "CGM");
}

/** How a change between two periods reads. Not being able to tell is not "no change". */
export const verdictText = {
  clear: "Clear change",
  possible: "Possible change",
  within_usual_variation: "Can't tell from this much data",
} as const;

export function signed(value: number, digits: number): string {
  const text = Math.abs(value).toFixed(digits);
  return Number(text) === 0 ? text : `${value > 0 ? "+" : "\u2212"}${text}`;
}

export const gapName = {
  no_signal: "No signal",
  pump_off: "Pump off",
  sensor_change: "Sensor change",
  unexplained: "Unexplained",
  not_worn: "No pump worn",
  clock_change: "Pump clock moved ahead",
  after_data: "After the last reading",
} as const;

export const purposeName = {
  meal: "Meal bolus",
  correction: "Manual correction",
  automatic: "Automatic correction",
  unknown: "Purpose not recorded",
} as const;

/** Local date and minute of an ISO instant in the review's timezone. */
export function localPoint(iso: string, timeZone: string): { date: string; minute: number } {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    })
      .formatToParts(new Date(iso))
      .map((p) => [p.type, p.value]),
  );
  return {
    date: `${parts.year}-${parts.month}-${parts.day}`,
    minute: Number(parts.hour) * 60 + Number(parts.minute),
  };
}

/** Link that opens a day with a stretch of it marked. */
export function exampleHref(start: string, end: string, timeZone: string): string {
  const a = localPoint(start, timeZone);
  const b = localPoint(end, timeZone);
  const to = b.date === a.date ? b.minute : 1440;
  return `/day/${a.date}?from=${a.minute}&to=${to}`;
}

/** All insulin in a day, or null when part of it is not known. */
export function dayTotal(day: ReviewDay): number | null {
  const parts = Object.values(day.insulin);
  return parts.some((v) => v === null) ? null : parts.reduce<number>((t, v) => t + v!, 0);
}

export function neighbours(days: ReviewDay[], date: string) {
  const i = days.findIndex((d) => d.date === date);
  return { previous: days[i - 1] ?? null, next: days[i + 1] ?? null };
}

export const changeName: Record<ReviewDay["changes"][number]["kind"], string> = {
  site: "Site change",
  refill: "Cartridge or tubing change",
  refill_after_shutdown: "Refill after a pump shutdown",
};

/** Why the carbs of a day and of its listed boluses differ. */
export function carbNotes(day: ReviewDay): string[] {
  const { earlier, later, undelivered } = day.carbs_apart;
  return [
    later ? `${later} g was entered before midnight for a bolus delivered after it, so that bolus is on the next day.` : "",
    earlier ? `${earlier} g on this day's boluses was entered before midnight and counts toward the day before.` : "",
    undelivered ? `${undelivered} g was entered with no delivered bolus on record.` : "",
  ].filter(Boolean);
}

/** Spells out the source names used in core/field_checks.py. */
export function evidence(checked: string): string {
  return checked
    .replace(/\bVENDOR:/g, "Pump event definitions:")
    .replace(/\bVENDOR (names?)\b/g, "Taken from the vendor's $1")
    .replace(/\bVENDOR maps\b/g, "The vendor's code lists")
    .replace(/\bLOG:/g, "One day of raw log:")
    .replace(/\bHISTORY:/g, "Stored history:");
}
