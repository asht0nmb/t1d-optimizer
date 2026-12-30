/**
 * The review bundle, written by apps/review/bundle.py. The Python side owns
 * every number here. The web app arranges and draws them.
 */

export type BandKey = "tbr2" | "tbr1" | "tir" | "tar1" | "tar2";
export type Bands = Record<BandKey, number>;
export type Purpose = "meal" | "correction" | "automatic" | "unknown";
export type GapCause = "no_signal" | "pump_off" | "sensor_change" | "unexplained" | "not_worn" | "clock_change" | "after_data";

export interface Span {
  from: number;
  to: number;
}
export interface Gap extends Span {
  cause: GapCause;
}
export interface Suspension extends Span {
  reason: string;
  alarm: string | null;
  open: boolean;
}
export interface Bolus {
  minute: number;
  units: number;
  purpose: Purpose;
  /** Null when no request matches the bolus. */
  carbs: number | null;
  food: number | null;
  correction: number | null;
  /** Units the user added or took away. 0 is no change, null is not known. */
  override: number | null;
  iob: number | null;
  carb_ratio: number | null;
  isf: number | null;
}
/** [minute of local day, mg/dL, 1 when the reading arrived late] */
export type Reading = [number, number, 0 | 1];
/** [minute, delivered U/h or null when unknown, programmed U/h when known] */
export type BasalStep = [number, number | null, (number | null)?];

export interface ReviewDay {
  date: string;
  weekday: string;
  coverage_pct: number;
  n: number;
  mean: number | null;
  low: number | null;
  high: number | null;
  bands: Bands | null;
  cgm: Reading[];
  gaps: Gap[];
  /** Minutes without readings in gaps too short to draw. */
  short_gaps: number;
  /** The clocks went back and the pump did not repeat the hour. */
  skipped_hour: boolean;
  suspensions: Suspension[];
  /** No pump gave insulin for a day or more around these times (record 0205). */
  not_worn: Span[];
  boluses: Bolus[];
  basal: BasalStep[];
  /** Null means the log does not cover that day, which is not zero. */
  insulin: Record<Purpose | "basal", number | null>;
  carbs: number | null;
  /** Grams entered on one side of midnight for a bolus listed on the other, or never delivered. */
  carbs_apart: { earlier: number; later: number; undelivered: number };
  /** Pumps that logged readings or basal this day. */
  pumps: number;
  alarms: { minute: number; name: string; category: string }[];
  changes: { minute: number; kind: "site" | "refill" | "refill_after_shutdown" }[];
}

export interface Metric {
  id: string;
  group: string;
  name: string;
  unit: string;
  digits: number;
  definition: string;
  source: string;
  decision: string;
  /** Stored columns this rests on whose labels nobody has confirmed. */
  unverified: string[];
  value: number | null;
  n: number;
  reason: string | null;
}

export interface AgpPoint {
  minute: number;
  p05: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
  n: number;
  /** Too few days behind this point to trust its spread. */
  sparse: boolean;
}

export interface Meal {
  date: string;
  minute: number;
  carbs: number;
  units: number | null;
  start: number | null;
  rise: number | null;
  to_peak: number | null;
  to_range: number | null;
  next_meal: boolean;
  /** Minutes since the meal, not minutes of the day. */
  trace: Reading[];
}

export interface Change {
  change: number | null;
  low: number | null;
  high: number | null;
  verdict: "clear" | "possible" | "within_usual_variation" | null;
  reason: string | null;
}

export interface ReviewWindow {
  days: number;
  start: string;
  end: string;
  n: number;
  coverage_pct: number;
  days_covered: number;
  sufficient: boolean;
  bands: Bands | null;
  metrics: Metric[];
  agp: AgpPoint[];
  insulin: ({ n_days: number; basal: number } & Record<Purpose, number>) | null;
  previous: {
    start: string;
    end: string;
    bands: Bands | null;
    coverage_pct: number;
    metrics: Record<string, number | null>;
    changes: Record<string, Change>;
    cautions: string[];
  } | null;
  /** Why there is no comparison, when there is none. */
  previous_reason: string | null;
}

export interface Fact {
  label: string;
  value: number | null;
  unit: string | null;
  display: string;
  n: number | null;
  n_unit?: string;
  window?: unknown;
  source?: string | null;
  method?: string | null;
}

export interface Finding {
  id: string;
  kind: string;
  title: string;
  direction?: string | null;
  strength: string;
  summary: string;
  fact_ids: string[];
  examples: { start: string; end: string; note?: string | null }[];
  caveats: string[];
  /** The pump settings in force then, as recorded. Context, not advice. */
  settings_in_effect?: string | null;
}

/** Written by insights.review.build_review. */
export interface FindingsDoc {
  schema_version: number | string;
  origin: string;
  facts: Record<string, Fact>;
  findings: Finding[];
  not_enough_data: { id: string; title?: string; reason: string }[];
  /** Judged, and not consistent enough to report. Absent in older files. */
  checked_not_reported?: { id: string; title: string; reason: string }[];
  /** Movement since the period before, or null when it can't be compared. */
  changes?: {
    previous_end: string;
    days: number;
    items: { id: string; title: string; text: string; verdict: Change["verdict"] }[];
    cautions: string[];
  } | null;
  narrative?: {
    author: string;
    overview: string;
    items: { finding_id: string; text: string; fact_ids: string[] }[];
    withheld_count: number;
  } | null;
  boundary?: string;
  data_quality?: { usable: boolean; notes: string[] } | null;
}

export type LabelStatus = "wrong" | "missing" | "unchecked" | "fixed";
export interface FieldLabel {
  id: string;
  table: string;
  field: string;
  title: string;
  status: LabelStatus;
  note: string;
  /** What the import code now does about it, before anyone has confirmed it. */
  update?: string;
  touches: string[];
}

export interface Column {
  table: string;
  name: string;
  label: string;
  unit: string;
  status: "verified" | "under_review" | "known_wrong";
  note: string;
  /** What the label was compared with. */
  checked: string;
}

export interface ReviewBundle {
  schema_version: number;
  origin: "synthetic" | "personal";
  generated_at: string;
  timezone: string;
  period: { start: string; end: string; days: number };
  targets: { very_low: number; low: number; high: number; very_high: number };
  windows: ReviewWindow[];
  days: ReviewDay[];
  meals: Meal[];
  meal_window: number;
  /** Hours without insulin from any pump after which none counts as worn. */
  idle_hours: number;
  findings: FindingsDoc | null;
  labels: FieldLabel[];
  columns: Column[];
  /** Which format the pump tables were saved in. Absent for synthetic data. */
  data_version?: { saved: number | null; current: number; relabelled?: boolean };
}
