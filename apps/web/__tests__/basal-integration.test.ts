import { describe, expect, it } from "vitest";
import { integrateBasalUnits } from "@/lib/basal";

const at = (time: string) => new Date(`2026-03-01T${time}:00Z`);
const dayEnd = new Date("2026-03-02T00:00:00Z");

describe("integrateBasalUnits", () => {
  it("counts each rate until the next record", () => {
    // 1.2 u/h for 5 minutes = 0.1, then 0.6 u/h for 10 minutes = 0.1, then a zero.
    const rows = [{ timestamp: at("06:00"), rate: 1.2 }, { timestamp: at("06:05"), rate: 0.6 }, { timestamp: at("06:15"), rate: 0 }];
    expect(integrateBasalUnits(rows, dayEnd)).toBeCloseTo(0.2, 6);
  });
  it("stops counting 15 minutes after a record when the log goes silent", () => {
    // 1 u/h for 15 minutes, twice. Not 24 units for the day.
    const rows = [{ timestamp: at("00:00"), rate: 1 }, { timestamp: at("06:00"), rate: 1 }];
    expect(integrateBasalUnits(rows, dayEnd)).toBeCloseTo(0.5, 6);
  });
  it("stops at the end of the day", () => {
    expect(integrateBasalUnits([{ timestamp: at("23:55"), rate: 1.2 }], dayEnd)).toBeCloseTo(0.1, 6);
  });
  it("does not let one pump's record cut another's short", () => {
    const rows = [{ timestamp: at("06:00"), rate: 1.2, pump: "A" }, { timestamp: at("06:01"), rate: 0, pump: "B" }, { timestamp: at("06:05"), rate: 0, pump: "A" }];
    expect(integrateBasalUnits(rows, dayEnd)).toBeCloseTo(0.1, 6);
  });
  it("returns 0 for no rows", () => {
    expect(integrateBasalUnits([], dayEnd)).toBe(0);
  });
});
