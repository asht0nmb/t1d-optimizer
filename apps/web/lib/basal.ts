/** A rate counts for at most this long after its record (decision 0003). */
const MAX_HOLD_MS = 15 * 60_000;

/**
 * Basal units over a day: each commanded rate (units per hour) counts until
 * the same pump's next record, for at most 15 minutes. The pump writes one
 * every five minutes, so a longer silence means it was off. The insulin page
 * applies the same rule in SQL (lib/queries/insulin.ts).
 *
 * Rows must be sorted by time and already filtered to the day.
 */
export function integrateBasalUnits(
  rows: { timestamp: Date; rate: number; pump?: string }[],
  dayEnd: Date,
): number {
  const next = new Map<string | undefined, number>();
  let total = 0;
  for (let i = rows.length - 1; i >= 0; i--) {
    const start = rows[i].timestamp.getTime();
    const end = Math.min(next.get(rows[i].pump) ?? Infinity, dayEnd.getTime(), start + MAX_HOLD_MS);
    if (end > start) total += (rows[i].rate * (end - start)) / 3_600_000;
    next.set(rows[i].pump, start);
  }
  return total;
}
