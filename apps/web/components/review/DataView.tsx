"use client";

import Link from "next/link";
import { useState } from "react";
import { Panel, HatchDefs, Swatch, useHatch, useWidth } from "@/components/review/parts";
import { clock, clockTick, dayLabel, duration, evidence, gapName, pct } from "@/lib/review/format";
import { linear } from "@/lib/review/geometry";
import type { Column, LabelStatus, ReviewBundle, ReviewDay } from "@/lib/review/types";

const sections: { status: LabelStatus; title: string; note: string }[] = [
  { status: "wrong", title: "Known to be wrong", note: "The stored values stand, but the name or the way rows were joined does not describe them." },
  { status: "missing", title: "Dropped on import", note: "The pump recorded these and the import left them out." },
  { status: "unchecked", title: "Not checked yet", note: "These may be right. Nobody has confirmed them against the pump." },
  { status: "fixed", title: "Corrected", note: "Confirmed and in use." },
];

export function DataView({ bundle }: { bundle: ReviewBundle }) {
  const gaps = bundle.days.flatMap((d) => d.gaps.filter((g) => g.cause !== "after_data" && g.cause !== "clock_change").map((g) => ({ ...g, date: d.date }))).sort((a, b) => b.to - b.from - (a.to - a.from));
  const w = bundle.windows[bundle.windows.length - 1];
  const made = new Intl.DateTimeFormat("en-US", { dateStyle: "long", timeStyle: "short", timeZone: bundle.timezone }).format(new Date(bundle.generated_at));
  return (
    <div className="space-y-6">
      <div className="max-w-[46rem]">
        <h1 className="text-3xl font-bold sm:text-4xl">Data quality</h1>
        <p className="mt-2 text-lg text-muted-foreground">
          {pct(w.coverage_pct)} of expected glucose readings are present between {dayLabel(bundle.period.start)} and {dayLabel(bundle.period.end)}.
          {" "}This page shows what is missing and which labels should not be trusted yet.
        </p>
      </div>

      <Panel title="When readings arrived" note="Solid means a reading was recorded. Hatching means nothing was recorded for more than 15 minutes.">
        <Coverage days={bundle.days} />
        <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
          <li className="flex items-center gap-1.5"><Swatch color="var(--c-in)" />Recorded on time</li>
          <li className="flex items-center gap-1.5"><Swatch color="var(--c-trace)" />Arrived late</li>
          <li className="flex items-center gap-1.5"><Swatch hatch />No readings</li>
        </ul>
        {gaps.length > 0 ? (
          <details className="mt-4">
            <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">All gaps, longest first ({gaps.length})</summary>
            <table className="figure-row mt-3 w-full max-w-2xl text-left">
              <thead><tr className="border-b border-border"><th className="py-1 pr-4 font-semibold">Day</th><th className="py-1 pr-4 font-semibold">From</th><th className="py-1 pr-4 text-right font-semibold">Length</th><th className="py-1 font-semibold">Likely cause</th></tr></thead>
              <tbody>
                {gaps.map((g) => (
                  <tr key={g.date + g.from} className="border-b border-border">
                    <td className="py-1 pr-4"><Link className="underline underline-offset-4" href={`/day/${g.date}?from=${g.from}&to=${g.to}`}>{dayLabel(g.date, "weekday")}</Link></td>
                    <td className="py-1 pr-4">{clock(g.from)}</td>
                    <td className="py-1 pr-4 text-right">{duration(g.to - g.from)}</td>
                    <td className="py-1">{gapName[g.cause]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        ) : null}
      </Panel>

      <Panel title="Labels to be careful with" note="From the read-through of the import code. The recorded values are not in question here; the names and joins are.">
        <div className="space-y-8">
          {sections.map((s) => {
            const rows = bundle.labels.filter((l) => l.status === s.status);
            if (rows.length === 0) return null;
            return (
              <section key={s.status}>
                <h3 className="text-lg font-semibold">{s.title} ({rows.length})</h3>
                <p className="text-muted-foreground">{s.note}</p>
                <dl className="mt-3 border-t border-border">
                  {rows.map((l) => (
                    <div key={l.id} className="grid gap-x-8 gap-y-1 border-b border-border py-3 md:grid-cols-[17rem_1fr]">
                      <dt>
                        <span className="font-semibold">{l.title}</span>
                        <span className="block text-sm text-muted-foreground">{l.table === "all" ? "every table" : `${l.table} table`}, {l.field}</span>
                      </dt>
                      <dd className="max-w-[70ch]">{l.note}{l.update ? <span className="mt-1 block"><strong className="font-semibold">Now, not yet confirmed:</strong> {l.update}</span> : null}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            );
          })}
        </div>
      </Panel>

      <Columns columns={bundle.columns} />

      <Panel title="About this review">
        <p className="max-w-[70ch]">
          {bundle.origin === "synthetic"
            ? "Everything here is made up by a program. It does not describe a real person."
            : "Built from the pump and sensor records stored on this computer."}{" "}
          The file was made on {made}. Times are shown in {bundle.timezone.replace(/_/g, " ")}.
        </p>
      </Panel>
    </div>
  );
}

const statusText = { verified: "Checked", under_review: "Not confirmed yet", known_wrong: "Wrong" } as const;

function Columns({ columns }: { columns: Column[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? columns : columns.filter((c) => c.status !== "verified" && c.name !== "timestamp_utc");
  const tables = [...new Set(shown.map((c) => c.table))];
  const checked = columns.filter((c) => c.status === "verified").length;
  return (
    <Panel
      title="Every stored column"
      note={`The import work checked the labels of ${checked} of ${columns.length} columns against stored data or the raw pump log. That is separate from a person reading them through. Each entry gives its evidence: the vendor's event definitions, one day of raw log, or several years of stored rows.`}
      action={
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="h-4 w-4" />
          Include checked columns
        </label>
      }
    >
      <div className="border-t border-border">
        {tables.map((t) => {
          const rows = shown.filter((c) => c.table === t);
          return (
            <details key={t} className="border-b border-border py-2.5">
              <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">{t} ({rows.length})</summary>
              <dl className="mt-2">
                {rows.map((c) => (
                  <div key={c.name} className="grid gap-x-8 py-2 md:grid-cols-[17rem_1fr]">
                    <dt className="break-words">
                      <span className="font-semibold">{c.name}</span>
                      <span className="block text-sm text-muted-foreground">{statusText[c.status]}</span>
                    </dt>
                    <dd className="max-w-[70ch]">{c.label}{c.unit ? `, in ${c.unit}` : ""}.{c.note ? <span className="block text-muted-foreground">{c.note}</span> : null}{c.checked ? <span className="block text-muted-foreground">Evidence: {evidence(c.checked)}</span> : null}</dd>
                  </div>
                ))}
              </dl>
            </details>
          );
        })}
      </div>
    </Panel>
  );
}

function Coverage({ days }: { days: ReviewDay[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(1000);
  const hatch = useHatch();
  const LEFT = 96, RIGHT = 52, ROW = 18;
  const x = linear(0, 1440, LEFT, width - RIGHT);
  const H = days.length * ROW + 26;
  return (
    <div ref={ref}>
      <svg width={width} height={H} role="img" aria-label="Readings recorded through each day. The gaps are listed in the table below.">
        <HatchDefs id={hatch.id} />
        {(width > 560 ? [0, 360, 720, 1080, 1440] : [0, 720, 1440]).map((t) => (
          <text key={t} x={x(t)} y="14" textAnchor={t === 0 ? "start" : t === 1440 ? "end" : "middle"} className="axis-label">{clockTick(t)}</text>
        ))}
        {days.map((d, i) => {
          const y = 22 + i * ROW;
          const late = runs(d);
          return (
            <g key={d.date}>
              <text x="0" y={y + 12} className="axis-label">{dayLabel(d.date, "weekday")}</text>
              <rect x={LEFT} y={y + 2} width={width - LEFT - RIGHT} height={ROW - 5} fill="var(--c-in)" />
              {late.map(([a, b]) => <rect key={a} x={x(a)} y={y + 2} width={Math.max(2, x(b) - x(a))} height={ROW - 5} fill="var(--c-trace)" />)}
              {d.gaps.map((g, i) => (
                <g key={i}>
                  <rect x={x(g.from)} y={y + 1} width={Math.max(2, x(g.to) - x(g.from))} height={ROW - 3} fill="hsl(var(--card))" />
                  <rect x={x(g.from)} y={y + 2} width={Math.max(2, x(g.to) - x(g.from))} height={ROW - 5} fill={hatch.fill} />
                </g>
              ))}
              <text x={width} y={y + 12} textAnchor="end" className="axis-label">{pct(d.coverage_pct)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** Stretches of consecutive readings that arrived late. */
function runs(day: ReviewDay): [number, number][] {
  const out: [number, number][] = [];
  for (const r of day.cgm) {
    if (!r[2]) continue;
    const last = out[out.length - 1];
    if (last && r[0] - last[1] <= 6) last[1] = r[0];
    else out.push([r[0], r[0]]);
  }
  return out;
}
