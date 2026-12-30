"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { BandBar, HatchDefs, LabelNote, Panel, Swatch, useHatch, useWidth } from "@/components/review/parts";
import { alarmName, carbNotes, changeName, clock, clockTick, dayLabel, dayTotal, duration, gapName, neighbours, pct, purposeName } from "@/lib/review/format";
import { areaTo, linear, linePath, rateAt, readingAt, segments, stepPath } from "@/lib/review/geometry";
import type { Bolus, ReviewBundle, ReviewDay, Span } from "@/lib/review/types";

const LEFT = 54;
const TICKS = [0, 180, 360, 540, 720, 900, 1080, 1260, 1440];
const purposeColor = {
  meal: "var(--c-meal)",
  correction: "var(--c-correction)",
  automatic: "var(--c-automatic)",
  unknown: "var(--c-unknown)",
} as const;

export function DayView({ bundle, date, mark }: { bundle: ReviewBundle; date: string; mark: Span | null }) {
  const router = useRouter();
  const day = bundle.days.find((d) => d.date === date);
  const [selected, setSelected] = useState<number | null>(null);
  const [compare, setCompare] = useState("");

  if (!day) {
    return (
      <div className="space-y-3">
        <h1 className="text-3xl font-bold">This day is outside the review</h1>
        <p>
          The review covers {dayLabel(bundle.period.start)} to {dayLabel(bundle.period.end)}.{" "}
          <Link className="font-semibold underline underline-offset-4" href={`/day/${bundle.period.end}`}>
            Open the last day
          </Link>
        </p>
      </div>
    );
  }
  const { previous, next } = neighbours(bundle.days, date);
  const other = bundle.days.find((d) => d.date === compare) ?? null;
  const step = "rounded-md border border-input bg-card px-3 py-1.5 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring";
  const total = dayTotal(day);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold sm:text-4xl">{dayLabel(day.date, "long")}</h1>
          <p className="mt-2 text-lg text-muted-foreground">
            {day.bands
              ? `${pct(day.bands.tir)} in range, between ${day.low} and ${day.high} mg/dL. ${pct(day.coverage_pct)} of readings present.${day.short_gaps >= 60 ? ` Gaps too short to draw add up to ${duration(day.short_gaps)}.` : ""}`
              : "No glucose readings were recorded on this day."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {previous ? <Link className={step} href={`/day/${previous.date}`}>Previous day</Link> : null}
          <select
            aria-label="Go to a day"
            className={step}
            value={day.date}
            onChange={(e) => router.push(`/day/${e.target.value}`)}
          >
            {[...bundle.days].reverse().map((d) => (
              <option key={d.date} value={d.date}>{dayLabel(d.date, "weekday")}</option>
            ))}
          </select>
          {next ? <Link className={step} href={`/day/${next.date}`}>Next day</Link> : null}
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_18.5rem]">
        <Panel
          title="Glucose, insulin and events"
          action={
            <label className="flex items-center gap-2 text-muted-foreground">
              Compare glucose with
              <select className={step + " text-foreground"} value={compare} onChange={(e) => setCompare(e.target.value)}>
                <option value="">no other day</option>
                {[...bundle.days].reverse().filter((d) => d.date !== day.date).map((d) => (
                  <option key={d.date} value={d.date}>{dayLabel(d.date, "weekday")}</option>
                ))}
              </select>
            </label>
          }
        >
          <DayChart
            day={day}
            other={other}
            targets={bundle.targets}
            mark={mark}
            selected={selected}
            onSelect={setSelected}
          />
          <Legend day={day} other={other} />
        </Panel>

        <aside className="space-y-6">
          {selected !== null && day.boluses[selected] ? (
            <BolusDetail bolus={day.boluses[selected]} bundle={bundle} onClose={() => setSelected(null)} />
          ) : null}
          <Panel title="Day totals">
            <BandBar bands={day.bands} />
            <dl className="mt-4 space-y-2">
              <Row name="Mean glucose" value={day.mean === null ? "No readings" : `${day.mean} mg/dL`} />
              <Row name="Carbs entered" value={day.carbs === null ? "Not known" : `${day.carbs} g`} />
              <Row name={<>Basal <LabelNote figure="basal" labels={bundle.labels} /></>} value={units(day.insulin.basal)} />
              <Row name="Meal boluses" value={units(day.insulin.meal)} />
              <Row name="Automatic corrections" value={units(day.insulin.automatic)} />
              {(day.insulin.correction ?? 0) > 0 ? <Row name="Manual corrections" value={units(day.insulin.correction)} /> : null}
              {(day.insulin.unknown ?? 0) > 0 ? <Row name="Purpose not recorded" value={units(day.insulin.unknown)} /> : null}
              <Row name={<>All insulin <LabelNote figure="tdd" labels={bundle.labels} /></>} value={units(total)} strong />
            </dl>
            {carbNotes(day).map((note) => <p key={note} className="mt-3 text-muted-foreground">{note}</p>)}
            {day.not_worn.length > 0 ? <p className="mt-3 text-muted-foreground">No pump gave any insulin for {bundle.idle_hours} hours or more around this time, so it counts as not worn. What insulin was taken then is not known.</p> : null}
            {day.skipped_hour ? <p className="mt-3 text-muted-foreground">The clocks went back on this day, but the pump did not repeat the hour. That hour counts as missing in the share of readings present, although no readings were lost.</p> : null}
            {day.pumps > 1 ? <p className="mt-3 text-muted-foreground">Two pumps recorded on this day. Repeated readings are counted once.{day.insulin.basal === null ? " Their basal records overlap or are incomplete, so basal is not known." : ""} Boluses and carbs logged by both would be counted twice.</p> : null}
          </Panel>
          <Events day={day} bundle={bundle} />
        </aside>
      </div>

      <Readings day={day} />
    </div>
  );
}

const units = (v: number | null) => (v === null ? "Not known" : `${v.toFixed(1)} units`);

function Row({ name, value, strong = false }: { name: React.ReactNode; value: string; strong?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-4 ${strong ? "border-t border-border pt-2 font-semibold" : ""}`}>
      <dt className={strong ? "" : "text-muted-foreground"}>{name}</dt>
      <dd className="figure-row whitespace-nowrap font-semibold">{value}</dd>
    </div>
  );
}

function DayChart({
  day, other, targets, mark, selected, onSelect,
}: {
  day: ReviewDay;
  other: ReviewDay | null;
  targets: ReviewBundle["targets"];
  mark: Span | null;
  selected: number | null;
  onSelect: (index: number | null) => void;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(820);
  const [minute, setMinute] = useState<number | null>(null);
  const hatch = useHatch();
  const G = 290, BOLUS = 100, BASAL = 84, PAD = 26;
  const bolusTop = G + PAD + 14, basalTop = bolusTop + BOLUS + PAD, axisTop = basalTop + BASAL;
  const height = axisTop + 26;

  const peak = Math.max(day.high ?? 0, other?.high ?? 0);
  const ceiling = peak > 300 ? 400 : 300;
  const x = linear(0, 1440, LEFT, width - 8);
  const y = linear(40, ceiling, G, 8);
  const maxUnits = Math.max(4, ...day.boluses.map((b) => b.units));
  const yb = linear(0, maxUnits * 1.25, bolusTop + BOLUS, bolusTop);
  const maxRate = Math.max(1.5, ...day.basal.map((b) => Math.max(b[1] ?? 0, b[2] ?? 0)));
  const yr = linear(0, maxRate * 1.1, basalTop + BASAL, basalTop);
  const segs = useMemo(() => segments(day.cgm), [day.cgm]);
  const ghost = useMemo(() => (other ? segments(other.cgm) : []), [other]);
  const id = hatch.id;

  const reading = minute === null ? null : readingAt(day.cgm, minute);
  const gap = minute === null ? null : day.gaps.find((g) => minute >= g.from && minute <= g.to);
  const idle = minute !== null && day.not_worn.some((s) => minute >= s.from && minute < s.to);
  const paused = minute === null ? null : day.suspensions.find((s) => minute >= s.from && minute < s.to);
  const rate = minute === null ? null : rateAt(day.basal, minute);
  const beside = minute === null || !other ? null : readingAt(other.cgm, minute);
  const parts = minute === null ? null : [
    clock(minute),
    reading ? `${reading[1]} mg/dL${reading[2] ? " (arrived late)" : ""}` : gap ? `no reading, ${gapName[gap.cause].toLowerCase()}` : "no reading",
    ...(other ? [beside ? `${beside[1]} mg/dL on ${dayLabel(other.date)}` : `no reading on ${dayLabel(other.date)}`] : []),
    idle ? "no pump worn, so insulin is not known" : paused ? "insulin suspended" : rate && rate[1] !== null ? `basal ${rate[1].toFixed(2)} units/h${rate[2] != null ? `, programmed ${rate[2].toFixed(2)}` : ""}` : "basal not known",
  ];
  const levels = [targets.very_low, targets.low, targets.high, targets.very_high, ...(ceiling > 300 ? [350] : [])];
  // Label meal and manual boluses, skipping any that would overprint.
  const labelled = new Set<number>();
  let lastX = -99;
  day.boluses.forEach((b, i) => {
    if (width > 620 && b.purpose !== "automatic" && x(b.minute) - lastX > 72) {
      labelled.add(i);
      lastX = x(b.minute);
    }
  });

  return (
    <div ref={ref}>
      <p className="figure-row mb-1 min-h-6">
        {parts ? <><strong>{parts[0]}</strong>{`: ${parts.slice(1).join("; ")}`}</> : (
          <span className="text-muted-foreground">Point at the chart to read a time. Select a bolus to see how it was made up.</span>
        )}
      </p>
      <svg
        width={width}
        height={height}
        role="group"
        aria-label={`Glucose, boluses and basal insulin for ${dayLabel(day.date, "long")}. A table of the readings follows below.`}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const m = ((e.clientX - box.left - LEFT) / (width - 8 - LEFT)) * 1440;
          setMinute(m < 0 || m > 1440 ? null : m);
        }}
        onPointerLeave={() => setMinute(null)}
        style={{ touchAction: "pan-y" }}
      >
        <HatchDefs id={id} />
        <clipPath id={`${id}hi`}><rect x="0" y="0" width={width} height={y(targets.high) - 0.75} /></clipPath>
        <clipPath id={`${id}vh`}><rect x="0" y="0" width={width} height={y(targets.very_high) - 0.75} /></clipPath>
        <clipPath id={`${id}lo`}><rect x="0" y={y(targets.low) + 0.75} width={width} height={G} /></clipPath>
        <clipPath id={`${id}vl`}><rect x="0" y={y(targets.very_low)} width={width} height={G} /></clipPath>

        {mark ? (
          <g>
            <rect x={x(mark.from)} y="0" width={Math.max(3, x(mark.to) - x(mark.from))} height={axisTop} fill="hsl(var(--accent))" />
          </g>
        ) : null}
        <rect x={LEFT} y={y(targets.high)} width={width - 8 - LEFT} height={y(targets.low) - y(targets.high)} fill="var(--c-target)" fillOpacity={mark ? 0.6 : 1} />
        {TICKS.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1="8" y2={axisTop} stroke="var(--c-grid)" />
            {width > 620 || t % (width > 420 ? 360 : 720) === 0 ? (
              <text x={x(t)} y={axisTop + 19} textAnchor={t === 0 ? "start" : t === 1440 ? "end" : "middle"} className="axis-label">{clockTick(t)}</text>
            ) : null}
          </g>
        ))}
        {levels.map((v) => (
          <g key={v}>
            <line x1={LEFT} x2={width - 8} y1={y(v)} y2={y(v)} stroke={v === targets.low || v === targets.high ? "var(--c-axis)" : "var(--c-grid)"} />
            {v !== targets.very_low || y(v) - y(targets.low) > 13 ? <text x={LEFT - 8} y={y(v) + 4} textAnchor="end" className="axis-label">{v}</text> : null}
          </g>
        ))}

        {day.gaps.map((g, i) => {
          const w = Math.max(3, x(g.to) - x(g.from));
          return (
            <g key={`g${i}`}>
              <rect x={x(g.from)} y="8" width={w} height={G - 8} fill={hatch.fill} opacity="0.7" />
              {w > 84 ? (
                <text x={x(g.from) + w / 2} y={y(125)} textAnchor="middle" className="chart-note" fontWeight="700" stroke="hsl(var(--card))" strokeWidth="6" paintOrder="stroke">
                  {gapName[g.cause]}
                </text>
              ) : null}
            </g>
          );
        })}
        {ghost.map((s, i) => (
          <path key={i} d={linePath(s, x, y)} fill="none" stroke="var(--c-unknown)" strokeWidth="1.5" strokeDasharray="5 4" />
        ))}
        {segs.map((s, i) => (
          <g key={i}>
            <path d={areaTo(s, targets.high, x, y)} fill="var(--c-high)" clipPath={`url(#${id}hi)`} />
            <path d={areaTo(s, targets.very_high, x, y)} fill="var(--c-very-high)" clipPath={`url(#${id}vh)`} />
            <path d={areaTo(s, targets.low, x, y)} fill="var(--c-low)" clipPath={`url(#${id}lo)`} />
            <path d={areaTo(s, targets.very_low, x, y)} fill="var(--c-very-low)" clipPath={`url(#${id}vl)`} />
            <path d={linePath(s, x, y)} fill="none" stroke="var(--c-trace)" strokeWidth="2" strokeLinejoin="round" />
          </g>
        ))}
        {day.cgm.filter((r) => r[2]).map((r, i) => (
          <circle key={i} cx={x(r[0])} cy={y(r[1])} r="2.6" fill="hsl(var(--card))" stroke="var(--c-trace)" strokeWidth="1.3" />
        ))}

        {day.changes.map((c) => (
          <g key={c.minute}>
            <line x1={x(c.minute)} x2={x(c.minute)} y1={G} y2={axisTop} stroke="hsl(var(--foreground))" strokeDasharray="2 3" />
            <text x={x(c.minute) + (c.minute > 1200 ? -5 : 5)} y={G + 15} textAnchor={c.minute > 1200 ? "end" : "start"} className="chart-note">{changeName[c.kind]}</text>
          </g>
        ))}

        <text x={LEFT - 8} y={bolusTop + 12} textAnchor="end" className="axis-label">units</text>
        <line x1={LEFT} x2={width - 8} y1={yb(0)} y2={yb(0)} stroke="var(--c-axis)" />
        {day.boluses.map((b, i) => (
          <g
            key={i}
            role="button"
            tabIndex={0}
            aria-pressed={selected === i}
            aria-label={`${purposeName[b.purpose]} at ${clock(b.minute)}, ${b.units.toFixed(1)} units${b.carbs ? `, ${b.carbs} grams` : ""}`}
            onClick={() => onSelect(selected === i ? null : i)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(selected === i ? null : i);
              }
            }}
            className="cursor-pointer outline-none [&:focus-visible>rect:first-child]:fill-[hsl(var(--accent))]"
          >
            <rect x={x(b.minute) - 11} y={bolusTop} width="22" height={BOLUS} fill={selected === i ? "hsl(var(--accent))" : "transparent"} />
            <rect x={x(b.minute) - 3} y={yb(b.units)} width="6" height={yb(0) - yb(b.units)} rx="2" fill={purposeColor[b.purpose]} />
            {labelled.has(i) ? (
              <text x={x(b.minute)} y={yb(b.units) - 6} textAnchor="middle" className="chart-note">
                {b.units.toFixed(1)} u{b.carbs ? `, ${b.carbs} g` : ""}
              </text>
            ) : null}
          </g>
        ))}

        <text x={LEFT - 8} y={basalTop + 12} textAnchor="end" className="axis-label">units/h</text>
        <path d={stepPath(day.basal, 1, 1440, x, yr, true)} fill="var(--c-basal)" />
        <path d={stepPath(day.basal, 2, 1440, x, yr)} fill="none" stroke="hsl(var(--foreground))" strokeWidth="1.5" strokeDasharray="4 3" />
        {day.not_worn.map((s, i) => {
          const w = Math.max(3, x(s.to) - x(s.from));
          return (
            <g key={`n${i}`}>
              <rect x={x(s.from)} y={basalTop} width={w} height={BASAL} fill={hatch.fill} opacity="0.7" />
              {w > 110 ? <text x={x(s.from) + w / 2} y={basalTop + BASAL / 2 + 5} textAnchor="middle" className="chart-note" fontWeight="700" stroke="hsl(var(--card))" strokeWidth="6" paintOrder="stroke">No pump worn</text> : null}
            </g>
          );
        })}
        {day.suspensions.map((s, i) => {
          const w = Math.max(3, x(s.to) - x(s.from));
          return (
            <g key={`s${i}`}>
              <rect x={x(s.from)} y={basalTop} width={w} height={BASAL} fill="hsl(var(--card))" />
              <rect x={x(s.from)} y={basalTop} width={w} height={BASAL} fill={hatch.dots} />
              {w > 90 ? <text x={x(s.from) + w / 2} y={basalTop + BASAL / 2 + 5} textAnchor="middle" className="chart-note" fontWeight="700" stroke="hsl(var(--card))" strokeWidth="6" paintOrder="stroke">Suspended</text> : null}
            </g>
          );
        })}
        <line x1={LEFT} x2={width - 8} y1={axisTop} y2={axisTop} stroke="var(--c-axis)" />
        {day.alarms.filter((a) => a.category !== "cgm_alert").map((a, i) => (
          <path key={i} d={`M${x(a.minute)} ${axisTop - 1}l-5 -9h10z`} fill="hsl(var(--foreground))" stroke="hsl(var(--card))" />
        ))}

        {mark ? (
          <text x={Math.min(x(mark.from) + 6, width - 110)} y="22" className="chart-note" fontWeight="700" stroke="hsl(var(--card))" strokeWidth="5" paintOrder="stroke">Marked time</text>
        ) : null}
        {minute !== null ? <line x1={x(minute)} x2={x(minute)} y1="8" y2={axisTop} stroke="hsl(var(--foreground))" strokeOpacity="0.6" pointerEvents="none" /> : null}
        {reading ? <circle cx={x(reading[0])} cy={y(reading[1])} r="5" fill="hsl(var(--foreground))" stroke="hsl(var(--card))" strokeWidth="2" pointerEvents="none" /> : null}
      </svg>
    </div>
  );
}

function Legend({ day, other }: { day: ReviewDay; other: ReviewDay | null }) {
  const purposes = (["meal", "automatic", "correction", "unknown"] as const).filter((p) => day.boluses.some((b) => b.purpose === p));
  return (
    <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
      {purposes.map((p) => (
        <li key={p} className="flex items-center gap-1.5"><Swatch color={purposeColor[p]} />{purposeName[p]}</li>
      ))}
      <li className="flex items-center gap-1.5"><Swatch color="var(--c-basal)" />Basal delivered</li>
      {day.basal.some((b) => b[2] != null) ? (
        <li className="flex items-center gap-1.5">
          <svg width="20" height="14" aria-hidden="true"><line x1="0" x2="20" y1="7" y2="7" stroke="hsl(var(--foreground))" strokeWidth="1.5" strokeDasharray="4 3" /></svg>
          Basal programmed
        </li>
      ) : null}
      {day.gaps.length > 0 || day.not_worn.length > 0 ? (
        <li className="flex items-center gap-1.5"><Swatch hatch />{day.not_worn.length === 0 ? "No readings" : day.gaps.length === 0 ? "No pump worn" : "No readings, or no pump worn"}</li>
      ) : null}
      {day.suspensions.length > 0 ? (
        <li className="flex items-center gap-1.5">
          <svg width="16" height="12" aria-hidden="true" className="rounded-sm border border-border">
            {[4, 11].flatMap((cx) => [3, 9].map((cy) => <circle key={`${cx}${cy}`} cx={cx} cy={cy} r="1.4" fill="hsl(var(--foreground))" fillOpacity="0.55" />))}
          </svg>
          Insulin suspended
        </li>
      ) : null}
      {day.cgm.some((r) => r[2]) ? (
        <li className="flex items-center gap-1.5">
          <svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="3.5" fill="none" stroke="var(--c-trace)" strokeWidth="1.5" /></svg>
          Reading arrived late
        </li>
      ) : null}
      {day.alarms.some((a) => a.category !== "cgm_alert") ? (
        <li className="flex items-center gap-1.5">
          <svg width="12" height="12" aria-hidden="true"><path d="M6 11L1 2h10z" fill="hsl(var(--foreground))" /></svg>
          Pump alarm
        </li>
      ) : null}
      {other ? <li>Dashed trace: {dayLabel(other.date, "weekday")}</li> : null}
    </ul>
  );
}

function BolusDetail({ bolus: b, bundle, onClose }: { bolus: Bolus; bundle: ReviewBundle; onClose: () => void }) {
  const line = (v: number | null, suffix = "units") => (v === null ? "Not recorded" : `${v.toFixed(2)} ${suffix}`);
  return (
    <Panel
      title={`${purposeName[b.purpose]}, ${clock(b.minute)}`}
      action={<button type="button" onClick={onClose} className="rounded px-1 underline underline-offset-4 outline-none focus-visible:ring-2 focus-visible:ring-ring">Close</button>}
      className="border-foreground"
    >
      <dl className="space-y-2">
        <Row name="Delivered" value={line(b.units)} />
        {b.carbs ? <Row name="Carbs entered" value={`${b.carbs} g`} /> : null}
        <Row name="Calculated for carbs" value={line(b.food)} />
        <Row name="Calculated for high glucose" value={line(b.correction)} />
        <Row
          name={<>Changed by hand <LabelNote figure="bolus_split" labels={bundle.labels} /></>}
          value={b.override === null ? "Not known" : b.override === 0 ? "No" : `${b.override > 0 ? "+" : ""}${b.override.toFixed(2)} units`}
        />
        <Row name="Insulin on board" value={line(b.iob)} />
        <Row name="Carb ratio" value={b.carb_ratio === null ? "Not recorded" : `1 unit per ${b.carb_ratio} g`} />
        <Row name="Correction factor" value={b.isf === null ? "Not recorded" : `1 unit per ${b.isf} mg/dL`} />
      </dl>
    </Panel>
  );
}

function Events({ day, bundle }: { day: ReviewDay; bundle: ReviewBundle }) {
  const rows = [
    ...day.alarms.map((a) => ({ minute: a.minute, text: alarmName(a.name) })),
    ...day.changes.map((c) => ({ minute: c.minute, text: changeName[c.kind] })),
    ...day.gaps.map((g) => ({ minute: g.from, text: g.cause === "after_data" ? "The data ends here" : g.cause === "clock_change" ? `Pump clock moved ahead ${duration(g.to - g.from)}` : `No readings for ${duration(g.to - g.from)} (${gapName[g.cause].toLowerCase()})` })),
    ...day.not_worn.map((s) => ({ minute: s.from, text: `No pump worn for ${duration(s.to - s.from)} of this day` })),
    ...day.suspensions.map((s) => ({
      minute: s.from,
      text: s.open
        ? `Insulin suspended for about ${duration(s.to - s.from)}, with no resume on record`
        : `Insulin suspended for ${duration(s.to - s.from)}${s.alarm ? ` (${alarmName(s.alarm).toLowerCase()})` : s.reason === "user" ? " by the user" : ""}`,
    })),
  ].sort((a, b) => a.minute - b.minute);
  return (
    <Panel title="Events" note={<LabelNote figure={["alarms", "suspensions"]} labels={bundle.labels} />}>
      {rows.length === 0 ? <p>No alarms, gaps, suspensions or site changes.</p> : (
        <ol className="space-y-2">
          {rows.map((r, i) => (
            <li key={i} className="grid grid-cols-[4.75rem_1fr] gap-2">
              <span className="figure-row text-muted-foreground">{clock(r.minute)}</span>
              <span>{r.text}</span>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

function Readings({ day }: { day: ReviewDay }) {
  return (
    <details className="rounded-md border border-border bg-card p-4 sm:p-5">
      <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">Readings as a table ({day.n})</summary>
      <div className="mt-4 max-h-96 overflow-auto">
        <table className="figure-row w-full max-w-lg text-left">
          <thead>
            <tr className="border-b border-border">
              <th className="py-1 pr-4 font-semibold">Time</th>
              <th className="py-1 pr-4 text-right font-semibold">mg/dL</th>
              <th className="py-1 font-semibold">Arrival</th>
            </tr>
          </thead>
          <tbody>
            {day.cgm.map((r, i) => (
              <tr key={i} className="border-b border-border">
                <td className="py-1 pr-4">{clock(r[0])}</td>
                <td className="py-1 pr-4 text-right">{r[1]}</td>
                <td className="py-1">{r[2] ? "Late" : "On time"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
