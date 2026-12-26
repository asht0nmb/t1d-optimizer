"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Panel, useWidth } from "@/components/review/parts";
import { clock, dayLabel } from "@/lib/review/format";
import { linear, linePath, segments } from "@/lib/review/geometry";
import type { Meal, Reading, ReviewBundle } from "@/lib/review/types";
import { cn } from "@/lib/utils";

const times = [
  { id: "morning", name: "Before 11 am", from: 0, to: 660 },
  { id: "midday", name: "11 am to 4 pm", from: 660, to: 960 },
  { id: "evening", name: "4 pm to 9 pm", from: 960, to: 1260 },
  { id: "late", name: "After 9 pm", from: 1260, to: 1440 },
];

/** Readings after a meal, on a clock that starts at the meal. */
export function afterMeal(bundle: ReviewBundle, meal: Meal): Reading[] {
  const i = bundle.days.findIndex((d) => d.date === meal.date);
  if (i < 0) return [];
  const shifted = (day: number, offset: number): Reading[] =>
    (bundle.days[day]?.cgm ?? []).map((r) => [r[0] + offset - meal.minute, r[1], r[2]]);
  return [...shifted(i, 0), ...shifted(i + 1, 1440)].filter((r) => r[0] >= -5 && r[0] <= bundle.meal_window);
}

export function MealsPanel({ bundle, since }: { bundle: ReviewBundle; since: string }) {
  const [time, setTime] = useState(times[0].id);
  const [hover, setHover] = useState<number | null>(null);
  const [ref, width] = useWidth<HTMLDivElement>(1100);
  const router = useRouter();
  const span = times.find((t) => t.id === time)!;
  const rows = useMemo(
    () =>
      bundle.meals
        .filter((m) => m.date >= since && m.minute >= span.from && m.minute < span.to)
        .map((meal) => ({ meal, trace: afterMeal(bundle, meal) })),
    [bundle, since, span],
  );
  const H = 300, LEFT = 44, BOTTOM = 28;
  const x = linear(0, bundle.meal_window, LEFT, width - 8);
  const top = Math.max(280, ...rows.flatMap((r) => r.trace.map((t) => t[1]))) + 10;
  const y = linear(40, top, H - BOTTOM, 8);
  const active = hover === null ? null : rows[hover];
  const { low, high } = bundle.targets;
  const open = (m: Meal) => router.push(`/day/${m.date}?from=${m.minute}&to=${Math.min(1440, m.minute + bundle.meal_window)}`);

  return (
    <Panel
      title="After each meal"
      note={`Every meal with carbs entered, lined up at the moment it started. Meals without enough readings in the next ${bundle.meal_window / 60} hours are left out.`}
      action={
        <div role="group" aria-label="Time of day" className="flex flex-wrap rounded-md border border-input p-0.5">
          {times.map((t) => (
            <button
              key={t.id}
              type="button"
              aria-pressed={t.id === time}
              onClick={() => { setTime(t.id); setHover(null); }}
              className={cn("rounded px-2.5 py-1 outline-none focus-visible:ring-2 focus-visible:ring-ring", t.id === time ? "bg-primary font-semibold text-primary-foreground" : "hover:bg-accent")}
            >
              {t.name}
            </button>
          ))}
        </div>
      }
    >
      <div ref={ref}>
        <p className="figure-row mb-1 min-h-6 text-muted-foreground">
          {active ? (
            <><strong className="text-foreground">{dayLabel(active.meal.date, "weekday")}, {clock(active.meal.minute)}</strong>: {active.meal.carbs} g{active.meal.units === null ? "" : `, ${active.meal.units.toFixed(1)} units`}{active.meal.start !== null && active.meal.rise !== null ? `, from ${active.meal.start} ${active.meal.rise >= 0 ? "up" : "down"} ${Math.abs(active.meal.rise)} mg/dL at the peak` : ""}{active.meal.next_meal ? ". Another meal followed inside this time" : ""}</>
          ) : rows.length === 0 ? "No meals with enough readings at this time of day." : `${rows.length} meals. Point at a line to read it, or select it to open that day.`}
        </p>
        <svg width={width} height={H} role="img" aria-label={`Glucose after ${rows.length} meals eaten ${span.name.toLowerCase()}. The same meals are listed in the table below.`} onPointerLeave={() => setHover(null)}>
          <rect x={LEFT} y={y(high)} width={width - 8 - LEFT} height={y(low) - y(high)} fill="var(--c-target)" />
          {[low, high, 250].map((v) => (
            <g key={v}>
              <line x1={LEFT} x2={width - 8} y1={y(v)} y2={y(v)} stroke={v === 250 ? "var(--c-grid)" : "var(--c-axis)"} />
              <text x={LEFT - 8} y={y(v) + 4} textAnchor="end" className="axis-label">{v}</text>
            </g>
          ))}
          {Array.from({ length: bundle.meal_window / 60 + 1 }, (_, h) => (
            <text key={h} x={x(h * 60)} y={H - 8} textAnchor={h === 0 ? "start" : h * 60 === bundle.meal_window ? "end" : "middle"} className="axis-label">{h === 0 ? "meal" : `${h} h`}</text>
          ))}
          {rows.map(({ meal, trace }, i) => {
            const d = segments(trace).map((s) => linePath(s, x, y)).join("");
            return (
              <g key={`${meal.date}${meal.minute}`} onPointerEnter={() => setHover(i)} onClick={() => open(meal)} className="cursor-pointer">
                <path d={d} fill="none" stroke="transparent" strokeWidth="12" />
                <path d={d} fill="none" stroke="var(--c-trace)" strokeOpacity={hover === null ? 0.5 : 0.18} strokeWidth="1.5" strokeLinejoin="round" />
              </g>
            );
          })}
          {active ? <path d={segments(active.trace).map((s) => linePath(s, x, y)).join("")} fill="none" stroke="var(--c-meal)" strokeWidth="3" strokeLinejoin="round" pointerEvents="none" /> : null}
        </svg>
        {rows.length > 0 ? (
          <details className="mt-3">
            <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">These meals as a table</summary>
            <div className="mt-3 overflow-x-auto">
              <table className="figure-row w-full min-w-[560px] max-w-3xl text-right">
                <thead><tr className="border-b border-border">{["Meal", "Carbs", "Bolus", "Start", "Rise", "To peak"].map((h, i) => <th key={h} className={`py-1 pr-3 font-semibold ${i ? "" : "text-left"}`}>{h}</th>)}</tr></thead>
                <tbody>
                  {rows.map(({ meal: m }) => (
                    <tr key={`${m.date}${m.minute}`} className="border-b border-border">
                      <td className="py-1 pr-3 text-left"><button type="button" className="underline underline-offset-4 outline-none focus-visible:ring-2 focus-visible:ring-ring" onClick={() => open(m)}>{dayLabel(m.date, "weekday")}, {clock(m.minute)}</button></td>
                      <td className="py-1 pr-3">{m.carbs} g</td>
                      <td className="py-1 pr-3">{m.units === null ? "Not known" : `${m.units.toFixed(1)} units`}</td>
                      <td className="py-1 pr-3">{m.start ?? "Not known"}</td>
                      <td className="py-1 pr-3">{m.rise ?? "Not known"}</td>
                      <td className="py-1 pr-3">{m.to_peak === null ? "Not known" : `${m.to_peak} min`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </div>
    </Panel>
  );
}
