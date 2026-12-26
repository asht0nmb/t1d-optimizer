import type { Span } from "@/lib/review/types";

/** The stretch of a day named by ?from=&to= in minutes, or null if unusable. */
export function parseMark(query: Record<string, string | string[] | undefined>): Span | null {
  const read = (v: string | string[] | undefined) => (typeof v === "string" && v !== "" ? Number(v) : NaN);
  const from = read(query.from);
  const to = read(query.to);
  if (!Number.isFinite(from) || !Number.isFinite(to)) return null;
  if (from < 0 || to > 1440 || to <= from) return null;
  return { from, to };
}
