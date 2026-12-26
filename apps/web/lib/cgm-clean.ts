import type { CgmPoint } from "@/lib/types/api";

/**
 * The CGM cleaning rule of core/cgm_quality.py (docs/decisions/0001 and 0200)
 * for the pages that read Supabase directly. Two forms, because some pages
 * fetch readings and others aggregate them in SQL.
 *
 * - "high" counts as 400 and "low" as 40. Other values are held to 40 to 400.
 * - A zero with no status means "no reading" and is left out.
 * - A reading within 150 seconds of the last one is a copy. Live beats late.
 */
const LOW = 40;
const HIGH = 400;
const COPY_SECONDS = 150;

export interface RawReading {
  timestamp: string;
  bg_mgdl: number | string | null;
  backfilled?: boolean | null;
  /** Present once migration 0004 has run. */
  glucose_status?: string | null;
}

function value(r: RawReading): number | null {
  if (r.glucose_status === "high") return HIGH;
  if (r.glucose_status === "low") return LOW;
  if (r.glucose_status === "do_not_show") return null;
  const bg = Number(r.bg_mgdl);
  return bg > 0 ? Math.min(HIGH, Math.max(LOW, bg)) : null;
}

/** Rows must be sorted by time. */
export function cleanCgm(rows: RawReading[]): CgmPoint[] {
  const kept: CgmPoint[] = [];
  for (const r of rows) {
    const bg = value(r);
    if (bg === null) continue;
    const point = { timestamp: r.timestamp, bg_mgdl: bg, backfilled: Boolean(r.backfilled) };
    const last = kept[kept.length - 1];
    if (last && Date.parse(r.timestamp) - Date.parse(last.timestamp) < COPY_SECONDS * 1000) {
      if (last.backfilled && !point.backfilled) kept[kept.length - 1] = point;
      continue;
    }
    kept.push(point);
  }
  return kept;
}

/**
 * CTEs ending in `clean_cgm(timestamp, bg_mgdl)`. `where` filters the table as
 * `c`. It must hold fixed text and $n placeholders, never user input.
 *
 * Copies are found by comparing neighbours, which matches the rule for pairs.
 * Three or more readings inside 150 seconds can keep a different one.
 */
export function cleanCgmSql(where: string): string {
  return `
    usable_cgm AS (
      SELECT * FROM (
        SELECT
          c.timestamp,
          COALESCE(c.backfilled, false) AS late,
          -- Read through jsonb so this works before and after migration 0004.
          CASE to_jsonb(c)->>'glucose_status'
            WHEN 'high' THEN ${HIGH}
            WHEN 'low' THEN ${LOW}
            WHEN 'do_not_show' THEN NULL
            ELSE CASE WHEN c.bg_mgdl > 0 THEN LEAST(GREATEST(c.bg_mgdl, ${LOW}), ${HIGH}) END
          END AS bg_mgdl
        FROM cgm c
        WHERE ${where}
      ) valued
      WHERE bg_mgdl IS NOT NULL
    ),
    paired_cgm AS (
      SELECT
        *,
        COALESCE(timestamp - LAG(timestamp) OVER w < interval '${COPY_SECONDS} seconds', false) AS near_before,
        COALESCE(LEAD(timestamp) OVER w - timestamp < interval '${COPY_SECONDS} seconds', false) AS near_after,
        LAG(late) OVER w AS late_before,
        LEAD(late) OVER w AS late_after
      FROM usable_cgm
      WINDOW w AS (ORDER BY timestamp, late)
    ),
    clean_cgm AS (
      SELECT timestamp, bg_mgdl
      FROM paired_cgm
      WHERE NOT (near_before AND (late OR NOT late_before))
        AND NOT (near_after AND late AND NOT late_after)
    )`;
}
