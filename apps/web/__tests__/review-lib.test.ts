import { describe, expect, it } from "vitest";
import { alarmName, clock, clockTick, dayLabel, dayTotal, duration, evidence, exampleHref, fixed, pct, signed, startingDays } from "@/lib/review/format";
import { agpLine, agpRibbon, linear, rateAt, readingAt, segments, stepPath } from "@/lib/review/geometry";
import { parseMark } from "@/lib/review/mark";
import demo from "@/demo/review.synthetic.json";
import type { Reading, ReviewDay, ReviewWindow } from "@/lib/review/types";

describe("format", () => {
  it("writes clock times", () => {
    expect([0, 65, 720, 1439, 1440].map(clock)).toEqual(["12:00 am", "1:05 am", "12:00 pm", "11:59 pm", "12:00 am"]);
    expect([0, 360, 720, 1080, 1440].map(clockTick)).toEqual(["midnight", "6 am", "noon", "6 pm", "midnight"]);
  });
  it("spells out where label evidence came from", () => {
    expect(evidence("VENDOR names for G7. LOG: 32 on every reading.")).toBe("Taken from the vendor's names for G7. One day of raw log: 32 on every reading.");
    for (const c of demo.columns) expect(evidence(c.checked)).not.toMatch(/VENDOR|HISTORY|\bLOG\b/);
  });
  it("keeps small percentages visible", () => {
    expect([0, 0.04, 0.15, 3.34, 68.7, 100].map(pct)).toEqual(["0%", "<0.1%", "0.1%", "3.3%", "69%", "100%"]);
  });
  it("shows 100% only when it is exact", () => {
    expect([99.4, 99.6, 100].map(pct)).toEqual(["99%", ">99%", "100%"]);
  });
  it("starts on the longest period that has a comparison", () => {
    const w = (days: number, compared: boolean) => ({ days, previous: compared ? {} : null }) as ReviewWindow;
    expect(startingDays([w(7, true), w(14, true), w(28, false)])).toBe(14);
    expect(startingDays([w(7, false), w(28, false)])).toBe(28);
  });
  it("does not shift dates by timezone", () => {
    expect(dayLabel("2026-02-01")).toBe("Feb 1");
    expect(dayLabel("2026-02-01", "weekday")).toBe("Sun, Feb 1");
  });
  it("says when a value is withheld", () => {
    expect(fixed(null, 1, "%")).toBe("Not shown");
    expect(fixed(7.099, 1, "%")).toBe("7.1%");
  });
  it("never adds up a day that is partly unknown", () => {
    const day = (basal: number | null) => ({ insulin: { basal, meal: 2, correction: 0, automatic: 1, unknown: 0 } }) as ReviewDay;
    expect([dayTotal(day(10)), dayTotal(day(null))]).toEqual([13, null]);
  });
  it("signs a change, except when it rounds to nothing", () => {
    expect([signed(3.14, 1), signed(-3.14, 1), signed(-0.04, 1)]).toEqual(["+3.1", "\u22123.1", "0.0"]);
  });
  it("names alarms, including unmapped ones", () => {
    expect(alarmName("battery_shutdown")).toBe("Battery shutdown");
    expect(alarmName("unknown_12")).toBe("Unknown 12");
    expect(alarmName("cgm_unavailable_alert")).toBe("CGM unavailable alert");
  });
  it("writes durations", () => {
    expect([40, 60, 95].map(duration)).toEqual(["40 min", "1 h", "1 h 35 min"]);
  });
  it("links an example to its local day and stops at midnight", () => {
    const tz = "America/Los_Angeles";
    expect(exampleHref("2026-01-08T21:20:00-08:00", "2026-01-08T23:00:00-08:00", tz)).toBe("/day/2026-01-08?from=1280&to=1380");
    expect(exampleHref("2026-01-09T05:20:00Z", "2026-01-09T10:00:00Z", tz)).toBe("/day/2026-01-08?from=1280&to=1440");
  });
});

describe("geometry", () => {
  const cgm: Reading[] = [[0, 100, 0], [5, 110, 0], [20, 120, 0], [36, 130, 0]];
  it("breaks the trace only where readings are over 15 minutes apart", () => {
    expect(segments(cgm).map((s) => s.length)).toEqual([3, 1]);
  });
  it("does not follow the clock when it steps back", () => {
    const night: Reading[] = [[110, 100, 0], [115, 101, 0], [60, 102, 0], [65, 103, 0]];
    expect(segments(night).map((s) => s.length)).toEqual([2, 2]);
    expect(rateAt([[0, 1], [120, null], [60, 2]], 90)?.[1]).toBe(2);
  });
  it("reads nothing inside a gap", () => {
    expect(readingAt(cgm, 6)?.[1]).toBe(110);
    expect(readingAt(cgm, 28)).toBeNull();
  });
  it("finds the rate in force", () => {
    expect(rateAt([[0, 0.8], [60, 1.2]], 59)?.[1]).toBe(0.8);
    expect(rateAt([[60, 1.2]], 30)).toBeNull();
  });
  it("clamps values to the axis", () => {
    const y = linear(40, 300, 100, 0);
    expect([y(40), y(300), y(500)]).toEqual([100, 0, 0]);
  });
  it("draws rates as steps", () => {
    const same = (v: number) => v;
    expect(stepPath([[0, 1], [10, 2]], 1, 20, same, same)).toBe("M0.0 1.0H10.0V2.0H20.0");
    expect(stepPath([[0, 1]], 2, 20, same, same)).toBe("");
  });
  it("leaves unknown rates blank and draws a true zero", () => {
    const same = (v: number) => v;
    expect(stepPath([[0, 1], [10, null], [15, 0]], 1, 20, same, same)).toBe("M0.0 1.0H10.0M15.0 0.0H20.0");
  });
  it("breaks the typical day where a bin is missing", () => {
    const p = (minute: number) => ({ minute, p05: 1, p25: 2, p50: 3, p75: 4, p95: 5, n: 9, sparse: false });
    const same = (v: number) => v;
    expect(agpLine([p(0), p(15), p(45), p(60)], "p50", same, same).match(/M/g)).toHaveLength(2);
    expect(agpRibbon([p(0), p(15), p(45), p(60)], "p05", "p95", same, same).match(/Z/g)).toHaveLength(2);
  });
});

describe("parseMark", () => {
  it("accepts a stretch inside one day and ignores anything else", () => {
    expect(parseMark({ from: "60", to: "120" })).toEqual({ from: 60, to: 120 });
    for (const q of [{}, { from: "60" }, { from: "120", to: "60" }, { from: "x", to: "9" }, { from: "", to: "9" }, { from: "-5", to: "9" }, { from: "0", to: "2000" }]) {
      expect(parseMark(q)).toBeNull();
    }
  });
});
