"use client";

import Link from "next/link";
import { useState } from "react";
import { LabelNote, Panel, Swatch, useWidth, WindowPicker } from "@/components/review/parts";
import { dayLabel, dayTotal, purposeName, windowOf } from "@/lib/review/format";
import { linear } from "@/lib/review/geometry";
import type { ReviewBundle, ReviewDay } from "@/lib/review/types";

const series = [
  { key: "basal", name: "Basal", color: "var(--c-basal)" },
  { key: "meal", name: purposeName.meal, color: "var(--c-meal)" },
  { key: "automatic", name: purposeName.automatic, color: "var(--c-automatic)" },
  { key: "correction", name: purposeName.correction, color: "var(--c-correction)" },
  { key: "unknown", name: purposeName.unknown, color: "var(--c-unknown)" },
] as const;

const sum = (d: ReviewDay) => series.reduce((t, s) => t + (d.insulin[s.key] ?? 0), 0);

export function InsulinView({ bundle }: { bundle: ReviewBundle }) {
  const options = bundle.windows.map((w) => w.days);
  const [days, setDays] = useState(options[options.length - 1]);
  const w = windowOf(bundle.windows, days);
  const shown = bundle.days.slice(-w.days);
  const used = series.filter((s) => shown.some((d) => (d.insulin[s.key] ?? 0) > 0));
  const average = w.insulin;
  const whole = average ? series.reduce((t, s) => t + average[s.key], 0) : 0;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[46rem]">
          <h1 className="text-3xl font-bold sm:text-4xl">Insulin</h1>
          <p className="mt-2 text-lg text-muted-foreground">
            {average ? `${whole.toFixed(1)} units on an average day, ${dayLabel(w.start)} to ${dayLabel(w.end)}.${average.n_days < w.days ? ` From the ${average.n_days} of ${w.days} days with complete insulin records.` : ""}` : "No day in this period has complete insulin records."}
          </p>
        </div>
        <WindowPicker options={options} value={days} onChange={setDays} />
      </div>

      {average ? (
        <Panel title="Average day" note={<>Insulin delivered, by what it was for. Basal leaves out time when insulin was suspended. <LabelNote figure={["basal", "tdd"]} labels={bundle.labels} /></>}>
          <dl className="grid gap-x-10 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
            {used.map((s) => (
              <div key={s.key}>
                <dt className="flex items-center gap-2 text-muted-foreground"><Swatch color={s.color} />{s.name}</dt>
                <dd className="text-2xl font-semibold">{average[s.key].toFixed(1)} units</dd>
                <dd className="text-muted-foreground">{whole > 0 ? Math.round((100 * average[s.key]) / whole) : 0}% of the total</dd>
              </div>
            ))}
          </dl>
        </Panel>
      ) : null}

      <Panel title="Each day" note="Select a day to open it.">
        <Bars days={shown} />
        <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
          {shown.some((d) => dayTotal(d) === null) ? <li>? Part of the insulin not known for that day</li> : null}
          {used.map((s) => <li key={s.key} className="flex items-center gap-1.5"><Swatch color={s.color} />{s.name}</li>)}
        </ul>
        <details className="mt-4">
          <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">Daily values as a table</summary>
          <div className="mt-3 overflow-x-auto">
            <table className="figure-row w-full min-w-[560px] text-right">
              <thead><tr className="border-b border-border"><th className="py-1 text-left font-semibold">Day</th>{used.map((s) => <th key={s.key} className="py-1 pl-4 font-semibold">{s.name}</th>)}<th className="py-1 pl-4 font-semibold">Total</th><th className="py-1 pl-4 font-semibold">Carbs</th></tr></thead>
              <tbody>
                {[...shown].reverse().map((d) => (
                  <tr key={d.date} className="border-b border-border">
                    <td className="py-1 text-left"><Link className="underline underline-offset-4" href={`/day/${d.date}`}>{dayLabel(d.date, "weekday")}</Link></td>
                    {used.map((s) => <td key={s.key} className="py-1 pl-4">{d.insulin[s.key] === null ? "Not known" : d.insulin[s.key]!.toFixed(1)}</td>)}
                    <td className="py-1 pl-4 font-semibold">{dayTotal(d)?.toFixed(1) ?? "Not known"}</td>
                    <td className="py-1 pl-4">{d.carbs === null ? "Not known" : `${d.carbs} g`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </Panel>
    </div>
  );
}

/** The day's amount in words, saying so when basal is not part of it. */
function describe(d: ReviewDay): string {
  if (d.insulin.meal === null) return d.insulin.basal === null ? "insulin not known" : `${d.insulin.basal.toFixed(1)} units of basal, boluses not known`;
  return `${sum(d).toFixed(1)} units${d.insulin.basal === null ? " of boluses, basal not known" : ""}`;
}

function Bars({ days }: { days: ReviewDay[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(1100);
  const [hover, setHover] = useState<number | null>(null);
  const H = 300, LEFT = 40, BOTTOM = 28;
  const max = Math.max(10, ...days.map(sum));
  const top = Math.ceil(max / 20) * 20;
  const y = linear(0, top, H - BOTTOM, 8);
  const slot = (width - LEFT) / days.length;
  const bar = Math.min(24, slot * 0.68);
  const every = Math.max(1, Math.ceil(64 / slot));
  const d = hover === null ? null : days[hover];
  return (
    <div ref={ref}>
      <p className="figure-row mb-1 min-h-6 text-muted-foreground">
        {d ? <><strong className="text-foreground">{dayLabel(d.date, "weekday")}</strong>: {describe(d)}. {series.filter((s) => (d.insulin[s.key] ?? 0) > 0).map((s) => `${s.name} ${d.insulin[s.key]!.toFixed(1)}`).join(", ")}.{d.carbs === null ? "" : ` ${d.carbs} g of carbs.`}</> : "Point at a bar to read it."}
      </p>
      <svg width={width} height={H} role="group" aria-label="Insulin delivered each day, in units" onPointerLeave={() => setHover(null)}>
        {[0, 20, 40, 60, 80, 100, 120].filter((v) => v <= top).map((v) => (
          <g key={v}>
            <line x1={LEFT} x2={width} y1={y(v)} y2={y(v)} stroke={v ? "var(--c-grid)" : "var(--c-axis)"} />
            <text x={LEFT - 8} y={y(v) + 4} textAnchor="end" className="axis-label">{v}</text>
          </g>
        ))}
        {days.map((day, i) => {
          const cx = LEFT + slot * (i + 0.5);
          let base = 0;
          return (
            <Link key={day.date} href={`/day/${day.date}`} aria-label={`${dayLabel(day.date, "weekday")}, ${describe(day)}`} className="outline-none [&:focus-visible>rect:first-child]:fill-[hsl(var(--accent))]">
              <rect x={cx - slot / 2} y="0" width={slot} height={H - BOTTOM} fill={hover === i ? "hsl(var(--muted))" : "transparent"} onPointerEnter={() => setHover(i)} />
              {series.map((s) => {
                const v = day.insulin[s.key] ?? 0;
                if (v <= 0) return null;
                const y0 = y(base), y1 = y(base + v);
                base += v;
                return <rect key={s.key} x={cx - bar / 2} y={y1} width={bar} height={Math.max(1, y0 - y1 - 2)} rx="1.5" fill={s.color} pointerEvents="none" />;
              })}
              {dayTotal(day) === null ? <text x={cx} y={y(base) - 6} textAnchor="middle" className="axis-label" aria-hidden="true">?</text> : null}
              {i % every === 0 ? <text x={cx} y={H - 8} textAnchor="middle" className="axis-label">{dayLabel(day.date)}</text> : null}
            </Link>
          );
        })}
      </svg>
    </div>
  );
}
