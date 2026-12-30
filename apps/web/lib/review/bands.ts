import type { BandKey } from "@/lib/review/types";

/** The five consensus glucose ranges, in order from lowest to highest. */
export const bandDefs: { key: BandKey; name: string; range: string; color: string }[] = [
  { key: "tbr2", name: "Very low", range: "under 54", color: "var(--c-very-low)" },
  { key: "tbr1", name: "Low", range: "54 to 69", color: "var(--c-low)" },
  { key: "tir", name: "In range", range: "70 to 180", color: "var(--c-in)" },
  { key: "tar1", name: "High", range: "181 to 250", color: "var(--c-high)" },
  { key: "tar2", name: "Very high", range: "over 250", color: "var(--c-very-high)" },
];
