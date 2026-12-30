"use client";

import { useMemo, useState } from "react";
import { MealsPanel } from "@/components/review/MealsPanel";
import { Panel, useWidth, WindowPicker } from "@/components/review/parts";
import { clock, clockTick, dayLabel, fixed, signed, startingDays, verdictText, windowOf } from "@/lib/review/format";
import { agpLine, agpRibbon, linear } from "@/lib/review/geometry";
import type { Change, Metric, ReviewBundle, ReviewWindow } from "@/lib/review/types";

const groups: Record<string, string> = {
  ranges: "Time in ranges",
  average: "Glucose level",
  variability: "How much it swings",
  risk: "Risk scores",
  episodes: "Lows and highs",
  insulin: "Insulin",
  meals: "Meals",
};

export function PatternsView({ bundle }: { bundle: ReviewBundle }) {
  const options = bundle.windows.map((w) => w.days);
  const [days, setDays] = useState(startingDays(bundle.windows));
  const w = windowOf(bundle.windows, days);
  const order = [...new Set(w.metrics.map((m) => m.group))];
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[46rem]">
          <h1 className="text-3xl font-bold sm:text-4xl">Patterns</h1>
          <p className="mt-2 text-lg text-muted-foreground">
            {dayLabel(w.start)} to {dayLabel(w.end)}, laid over one 24-hour day.
          </p>
        </div>
        <WindowPicker options={options} value={days} onChange={setDays} />
      </div>
      <Panel title="A typical day" note="The line is the middle reading at each time of day. Half of all readings fall inside the dark band and nine in ten inside the light one.">
        {w.agp.length ? <AgpChart w={w} targets={bundle.targets} /> : <p>No readings in this period.</p>}
      </Panel>
      <MealsPanel bundle={bundle} since={w.start} />
      <Panel
        title="Metrics"
        note={w.previous ? `Compared with ${dayLabel(w.previous.start)} to ${dayLabel(w.previous.end)}. The range beside each change shows how far off it could be, given how much days differ. A change uses only days with enough readings or complete insulin records, so it can differ from the two columns before it. It does not say what caused it.` : w.previous_reason ?? undefined}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-muted-foreground">
              <tr className="border-b border-border">
                <th className="w-1/4 py-2 pr-4 font-normal">Metric</th>
                <th className="py-2 pr-4 text-right font-normal">This period</th>
                {w.previous ? <><th className="hidden py-2 pr-4 text-right font-normal sm:table-cell">Before</th><th className="hidden py-2 pr-6 text-right font-normal md:table-cell">Change</th></> : null}
                <th className="hidden w-1/2 py-2 font-normal md:table-cell">What it means</th>
              </tr>
            </thead>
            {order.map((g) => (
              <tbody key={g}>
                <tr><th colSpan={5} scope="rowgroup" className="pb-1 pt-5 text-lg font-semibold">{groups[g] ?? g}</th></tr>
                {w.metrics.filter((m) => m.group === g).map((m) => <MetricRow key={m.id} m={m} before={w.previous?.metrics[m.id] ?? null} change={w.previous?.changes[m.id]} compared={w.previous !== null} />)}
              </tbody>
            ))}
          </table>
        </div>
        {w.previous?.cautions.map((c) => <p key={c} className="mt-3 text-muted-foreground">{c}</p>)}
      </Panel>
    </div>
  );
}

function MetricRow({ m, before, change, compared }: { m: Metric; before: number | null; change: Change | undefined; compared: boolean }) {
  const about = (
    <>
      {m.value === null && m.reason ? <span className="font-semibold">{m.reason} </span> : null}
      {m.definition}
      <span className="hidden text-sm text-muted-foreground md:block">{m.source}. Definition {m.decision}.</span>
      {m.unverified.length > 0 ? (
        <span className="block text-sm text-muted-foreground">Rests on labels nobody has checked yet: {m.unverified.join(", ")}.</span>
      ) : null}
    </>
  );
  return (
    <tr className="border-b border-border align-top">
      <th scope="row" className="w-full py-2.5 pr-4 font-normal md:w-auto">
        {m.name}
        <span className="mt-0.5 block text-base text-muted-foreground md:hidden">
          {about}
          {change?.verdict && change.change !== null && change.low !== null && change.high !== null ? (
            <span className="figure-row block">Changed by {signed(change.change, m.digits)} ({signed(change.low, m.digits)} to {signed(change.high, m.digits)}). {verdictText[change.verdict]}.</span>
          ) : null}
        </span>
      </th>
      <td className="figure-row whitespace-nowrap py-2.5 pr-4 text-right font-semibold">{fixed(m.value, m.digits, short(m.unit))}</td>
      {compared ? (
        <>
          <td className="figure-row hidden whitespace-nowrap py-2.5 pr-4 text-right text-muted-foreground sm:table-cell">{fixed(before, m.digits, short(m.unit))}</td>
          <td className="figure-row hidden py-2.5 pr-6 text-right md:table-cell">
            {change?.verdict && change.change !== null && change.low !== null && change.high !== null ? (
              <>
                <span className={`whitespace-nowrap ${change.verdict === "within_usual_variation" ? "" : "font-semibold"}`}>{signed(change.change, m.digits)}</span>
                <span className="block whitespace-nowrap text-sm text-muted-foreground">{signed(change.low, m.digits)} to {signed(change.high, m.digits)}</span>
                <span className="block text-sm text-muted-foreground">{verdictText[change.verdict]}</span>
              </>
            ) : <span className="text-sm text-muted-foreground">{change?.verdict && change.change === 0 ? "Same in both periods" : "Not compared"}</span>}
          </td>
        </>
      ) : null}
      <td className="hidden py-2.5 md:table-cell">{about}</td>
    </tr>
  );
}

/** Units short enough for a table column. */
function short(unit: string): string {
  return unit.replace("minutes", "min").replace(" per day", "/day").replace(" per week", "/week").replace(" per hour", "/h").replace(/^per /, "a ");
}

function AgpChart({ w, targets }: { w: ReviewWindow; targets: ReviewBundle["targets"] }) {
  const [ref, width] = useWidth<HTMLDivElement>(1100);
  const [minute, setMinute] = useState<number | null>(null);
  const H = 360, LEFT = 44, RIGHT = width > 560 ? 86 : 8, BOTTOM = 28;
  const pts = w.agp;
  const ceiling = Math.max(300, Math.ceil(Math.max(...pts.map((p) => p.p95)) / 50) * 50);
  const x = linear(0, 1440, LEFT, width - RIGHT);
  const y = linear(40, ceiling, H - BOTTOM, 8);
  const at = useMemo(() => (minute === null ? null : pts.find((p) => minute >= p.minute && minute < p.minute + 15) ?? null), [minute, pts]);
  const last = pts[pts.length - 1];
  const ends = [
    { key: "p95", text: "95th", v: last.p95 }, { key: "p75", text: "75th", v: last.p75 }, { key: "p50", text: "Median", v: last.p50 },
    { key: "p25", text: "25th", v: last.p25 }, { key: "p05", text: "5th", v: last.p05 },
  ];
  return (
    <div ref={ref}>
      <p className="figure-row mb-1 min-h-6 text-muted-foreground">
        {at ? (
          <><strong className="text-foreground">{clock(at.minute)}</strong>: median {at.p50.toFixed(0)}, half between {at.p25.toFixed(0)} and {at.p75.toFixed(0)}, nine in ten between {at.p05.toFixed(0)} and {at.p95.toFixed(0)} mg/dL ({at.n} readings{at.sparse ? ", too few days to rely on" : ""})</>
        ) : "Point at the chart to read a time of day."}
      </p>
      <svg
        width={width}
        height={H}
        role="img"
        aria-label={`Typical day over ${w.days} days. Values for each hour are in the table below the chart.`}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const m = ((e.clientX - box.left - LEFT) / (width - RIGHT - LEFT)) * 1440;
          setMinute(m < 0 || m >= 1440 ? null : m);
        }}
        onPointerLeave={() => setMinute(null)}
        style={{ touchAction: "pan-y" }}
      >
        <path d={agpRibbon(pts, "p05", "p95", x, y)} fill="var(--c-trace)" fillOpacity="0.14" />
        <path d={agpRibbon(pts, "p25", "p75", x, y)} fill="var(--c-trace)" fillOpacity="0.26" />
        {[0, 180, 360, 540, 720, 900, 1080, 1260, 1440].map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1="8" y2={H - BOTTOM} stroke="var(--c-grid)" />
            {width > 620 || t % (width > 420 ? 360 : 720) === 0 ? <text x={x(t)} y={H - 8} textAnchor={t === 0 ? "start" : t === 1440 ? "end" : "middle"} className="axis-label">{clockTick(t)}</text> : null}
          </g>
        ))}
        {[targets.very_low, targets.low, targets.high, targets.very_high].map((v) => (
          <g key={v}>
            <line x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} stroke={v === targets.low || v === targets.high ? "hsl(var(--foreground))" : "var(--c-grid)"} strokeOpacity={v === targets.low || v === targets.high ? 0.55 : 1} />
            <text x={LEFT - 8} y={y(v) + 4} textAnchor="end" className="axis-label">{v}</text>
          </g>
        ))}
        <path d={agpLine(pts, "p50", x, y)} fill="none" stroke="var(--c-trace)" strokeWidth="3" strokeLinejoin="round" />
        {RIGHT > 40 ? ends.map((e) => (
          <text key={e.key} x={width - RIGHT + 8} y={y(e.v) + 4} className="axis-label" fontWeight={e.key === "p50" ? 700 : 400}>{e.text}</text>
        )) : null}
        {at ? (
          <g pointerEvents="none">
            <line x1={x(at.minute + 7.5)} x2={x(at.minute + 7.5)} y1="8" y2={H - BOTTOM} stroke="hsl(var(--foreground))" strokeOpacity="0.6" />
            <circle cx={x(at.minute + 7.5)} cy={y(at.p50)} r="5" fill="hsl(var(--foreground))" stroke="hsl(var(--card))" strokeWidth="2" />
          </g>
        ) : null}
      </svg>
      <p className="mt-2 text-muted-foreground">
        Lines at {targets.low} and {targets.high} mark the target range.
        {pts.some((p) => p.sparse) ? " Some times of day rest on fewer than five days, so their bands are rough." : ""}
      </p>
      <details className="mt-3">
        <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">Hourly values as a table</summary>
        <div className="mt-3 overflow-x-auto">
          <table className="figure-row w-full max-w-2xl text-right">
            <thead><tr className="border-b border-border">{["Time", "5th", "25th", "Median", "75th", "95th", "Readings"].map((h, i) => <th key={h} className={`py-1 pr-3 font-semibold ${i ? "" : "text-left"}`}>{h}</th>)}</tr></thead>
            <tbody>
              {pts.filter((p) => p.minute % 60 === 0).map((p) => (
                <tr key={p.minute} className="border-b border-border">
                  <td className="py-1 pr-3 text-left">{clock(p.minute)}</td>
                  {[p.p05, p.p25, p.p50, p.p75, p.p95].map((v, i) => <td key={i} className="py-1 pr-3">{v.toFixed(0)}</td>)}
                  <td className="py-1 pr-3">{p.n}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
