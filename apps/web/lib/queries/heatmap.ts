import { queryRows } from "@/lib/queries/db";
import { cleanCgmSql } from "@/lib/cgm-clean";
import { dayRangeUtc } from "@/lib/dates";
import type { HeatmapCell, HeatmapResponse } from "@/lib/types/api";

interface HeatmapRow {
  day: string;
  hour: number;
  avg_bg: string | null;
  median_bg: string | null;
  n: string;
}

export async function fetchHeatmap(
  dateFrom: string,
  dateTo: string,
  timezone: string,
  pumpSerial?: string,
): Promise<HeatmapResponse> {
  const { since, until } = dayRangeUtc(dateFrom, dateTo, timezone);
  const params: unknown[] = [since.toISOString(), until.toISOString(), timezone];
  let pumpClause = "";
  if (pumpSerial) {
    params.push(pumpSerial);
    pumpClause = `AND c.pump_serial = $${params.length}`;
  }

  const sql = `
    WITH ${cleanCgmSql(`c.timestamp >= $1::timestamptz AND c.timestamp < $2::timestamptz ${pumpClause}`)}
    SELECT
      (timestamp AT TIME ZONE $3)::date AS day,
      EXTRACT(HOUR FROM timestamp AT TIME ZONE $3)::int AS hour,
      AVG(bg_mgdl)::float AS avg_bg,
      PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY bg_mgdl)::float AS median_bg,
      COUNT(*)::int AS n
    FROM clean_cgm
    GROUP BY 1, 2
    ORDER BY 1, 2
  `;

  const rows = await queryRows<HeatmapRow>(sql, params);
  const cells: HeatmapCell[] = rows.map((r) => ({
    date:
      typeof r.day === "string"
        ? r.day.slice(0, 10)
        : new Date(r.day).toISOString().slice(0, 10),
    hour: Number(r.hour),
    avg_bg: r.avg_bg != null ? Number(r.avg_bg) : null,
    median_bg: r.median_bg != null ? Number(r.median_bg) : null,
    n: Number(r.n),
  }));

  return { cells, date_from: dateFrom, date_to: dateTo };
}
