import type { AgpPoint, BasalStep, Reading } from "@/lib/review/types";

/** Readings further apart than this are not joined by a line. */
export const JOIN_LIMIT_MIN = 15;

export type Scale = (value: number) => number;

export function linear(d0: number, d1: number, r0: number, r1: number): Scale {
  const k = (r1 - r0) / (d1 - d0);
  return (v) => r0 + (Math.min(Math.max(v, Math.min(d0, d1)), Math.max(d0, d1)) - d0) * k;
}

/** Split readings wherever the trace falls silent. */
export function segments(cgm: Reading[], limit = JOIN_LIMIT_MIN): Reading[][] {
  const out: Reading[][] = [];
  for (const r of cgm) {
    const current = out[out.length - 1];
    const step = current ? r[0] - current[current.length - 1][0] : 0;
    // The clock steps back once a year, and a line must not follow it.
    if (current && step >= 0 && step <= limit) current.push(r);
    else out.push([r]);
  }
  return out;
}

const f = (n: number) => n.toFixed(1);

export function linePath(points: Reading[], x: Scale, y: Scale): string {
  return points.map((p, i) => `${i ? "L" : "M"}${f(x(p[0]))} ${f(y(p[1]))}`).join("");
}

/** The area between a trace and a level, to be clipped to one side of it. */
export function areaTo(points: Reading[], level: number, x: Scale, y: Scale): string {
  if (points.length < 2) return "";
  const last = points[points.length - 1];
  return `${linePath(points, x, y)}L${f(x(last[0]))} ${f(y(level))}L${f(x(points[0][0]))} ${f(y(level))}Z`;
}

/** Width of one profile bin. A missing bin leaves a break. */
export const AGP_STEP = 15;

type AgpKey = "p05" | "p25" | "p50" | "p75" | "p95";

export function agpLine(points: AgpPoint[], key: AgpKey, x: Scale, y: Scale): string {
  return points
    .map((p, i) => {
      const joined = i > 0 && p.minute - points[i - 1].minute <= AGP_STEP;
      return `${joined ? "L" : "M"}${f(x(p.minute + 7.5))} ${f(y(p[key]))}`;
    })
    .join("");
}

export function agpRibbon(points: AgpPoint[], lo: AgpKey, hi: AgpKey, x: Scale, y: Scale): string {
  const runs: AgpPoint[][] = [];
  for (const p of points) {
    const run = runs[runs.length - 1];
    if (run && p.minute - run[run.length - 1].minute <= AGP_STEP) run.push(p);
    else runs.push([p]);
  }
  return runs
    .filter((run) => run.length > 1)
    .map((run) => {
      const top = run.map((p) => `${f(x(p.minute + 7.5))} ${f(y(p[hi]))}`);
      const bottom = [...run].reverse().map((p) => `${f(x(p.minute + 7.5))} ${f(y(p[lo]))}`);
      return `M${top.join("L")}L${bottom.join("L")}Z`;
    })
    .join("");
}

/** Step path for rates; `column` 1 is delivered, 2 is programmed. */
export function stepPath(
  steps: BasalStep[],
  column: 1 | 2,
  end: number,
  x: Scale,
  y: Scale,
  close = false,
): string {
  let d = "";
  let startX: string | null = null;
  const finish = (minute: number) => {
    if (startX === null) return;
    d += `H${f(x(minute))}`;
    if (close) d += `V${f(y(0))}H${startX}Z`;
    startX = null;
  };
  for (const s of steps) {
    const v = s[column];
    if (v == null) {
      finish(s[0]);
    } else if (startX === null) {
      startX = f(x(s[0]));
      d += `M${startX} ${f(y(v))}`;
    } else {
      d += `H${f(x(s[0]))}V${f(y(v))}`;
    }
  }
  finish(end);
  return d;
}

/** Nearest reading within `limit` minutes, or null inside a gap. */
export function readingAt(cgm: Reading[], minute: number, limit = 6): Reading | null {
  let best: Reading | null = null;
  for (const r of cgm) {
    if (Math.abs(r[0] - minute) <= limit && (!best || Math.abs(r[0] - minute) < Math.abs(best[0] - minute))) {
      best = r;
    }
  }
  return best;
}

/** Rate in force at a minute. */
export function rateAt(steps: BasalStep[], minute: number): BasalStep | null {
  let current: BasalStep | null = null;
  for (const s of steps) {
    if (s[0] <= minute) current = s;
  }
  return current;
}
