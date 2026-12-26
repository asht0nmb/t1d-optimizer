import { describe, expect, it } from "vitest";
import { cleanCgm } from "@/lib/cgm-clean";

const row = (time: string, bg_mgdl: number, more = {}) => ({ timestamp: `2026-03-01T${time}Z`, bg_mgdl, backfilled: false, ...more });
const values = (rows: ReturnType<typeof row>[]) => cleanCgm(rows).map((p) => p.bg_mgdl);

// The same known answers as docs/decisions/0200.
describe("cleanCgm", () => {
  it("leaves out zeros and holds the rest to 40 to 400", () => {
    expect(values([row("12:00:00", 0), row("12:05:00", 30), row("12:10:00", 100), row("12:15:00", 500)])).toEqual([40, 100, 400]);
  });
  it("keeps the live copy of a reading that arrived twice", () => {
    const late = row("12:00:00", 90, { backfilled: true });
    expect(values([late, row("12:00:30", 100)])).toEqual([100]);
    expect(values([row("12:00:00", 100), { ...late, timestamp: "2026-03-01T12:00:30Z" }])).toEqual([100]);
    expect(values([late, row("12:02:30", 100)])).toEqual([90, 100]);
  });
  it("lets the status decide what a zero means", () => {
    const zero = (time: string, glucose_status: string) => row(time, 0, { glucose_status });
    expect(values([zero("12:00:00", "high"), zero("12:05:00", "low"), zero("12:10:00", "do_not_show")])).toEqual([400, 40]);
  });
});
