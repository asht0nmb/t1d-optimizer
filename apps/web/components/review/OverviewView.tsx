"use client";

import Link from "next/link";
import { useState } from "react";
import { DayStrips } from "@/components/review/DayStrips";
import { FindingSummary } from "@/components/review/FindingsView";
import { BandBar, LabelNote, Panel, Swatch, WindowPicker } from "@/components/review/parts";
import { dayLabel, duration, fixed, gapName, pct, windowOf } from "@/lib/review/format";
import type { GapCause, ReviewBundle, ReviewWindow } from "@/lib/review/types";

const headline = ["mean_glucose", "gmi", "cv"];

export function OverviewView({ bundle }: { bundle: ReviewBundle }) {
  const options = bundle.windows.map((w) => w.days);
  const [days, setDays] = useState(options.includes(14) ? 14 : options[0]);
  const w = windowOf(bundle.windows, days);
  const shown = bundle.days.slice(-w.days);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
        <div className="max-w-[46rem]">
          <h1 className="text-balance text-3xl font-bold leading-tight sm:text-4xl">
            {w.bands && w.coverage_pct < 70
              ? `Too few readings to judge these ${w.days} days`
              : w.bands
              ? `In range ${pct(w.bands.tir)} of the time over ${w.days} days`
              : `No readings in the last ${w.days} days`}
          </h1>
          <p className="mt-2 text-lg text-muted-foreground">
            {dayLabel(w.start)} to {dayLabel(w.end)}. {pct(w.coverage_pct)} of expected readings are present
            {w.bands && w.coverage_pct < 70 ? `. Of those, ${pct(w.bands.tir)} are in range` : ""}
            {w.previous?.bands && w.bands ? `${change(w)}` : ""}.
          </p>
        </div>
        <WindowPicker options={options} value={days} onChange={setDays} />
      </div>

      <section aria-label="Time in each glucose range" className="rounded-md border border-border bg-card p-4 sm:p-5">
        <BandBar bands={w.bands} labels />
        <dl className="mt-5 grid gap-x-10 gap-y-4 border-t border-border pt-4 sm:grid-cols-3">
          {headline.map((id) => {
            const m = w.metrics.find((x) => x.id === id);
            if (!m) return null;
            return (
              <div key={id}>
                <dt className="text-muted-foreground">{m.name} {id === "mean_glucose" ? <LabelNote figure="glucose" labels={bundle.labels} /> : null}</dt>
                <dd className="text-2xl font-semibold">{fixed(m.value, m.digits, m.unit)}</dd>
                <dd className="mt-0.5 text-muted-foreground">{m.value === null ? m.reason : m.definition}</dd>
              </div>
            );
          })}
        </dl>
      </section>

      <Panel
        title="Day by day"
        action={
          <ul className="flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
            <li className="flex items-center gap-1.5"><Swatch color="var(--c-high)" />High</li>
            <li className="flex items-center gap-1.5"><Swatch color="var(--c-very-high)" />Very high</li>
            <li className="flex items-center gap-1.5"><Swatch color="var(--c-low)" />Low</li>
            <li className="flex items-center gap-1.5"><Swatch hatch />No readings</li>
          </ul>
        }
      >
        <DayStrips days={shown} targets={bundle.targets} />
      </Panel>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <FindingSummary bundle={bundle} />
        <MissingData bundle={bundle} days={w.days} />
      </div>
    </div>
  );
}

function change(w: ReviewWindow): string {
  // The change, its size and its verdict all come from the same comparison.
  const c = w.previous!.changes.time_in_range;
  if (!c?.verdict || c.change === null) return "";
  const against = `the ${w.days} days before`;
  const points = Math.abs(Math.round(c.change));
  if (c.verdict === "within_usual_variation") return `. Compared with ${against}, no clear difference in time in range`;
  const size = points === 0 ? "less than a point" : `${points} ${points === 1 ? "point" : "points"}`;
  return `. Time in range is ${size} ${c.change > 0 ? "higher" : "lower"} than in ${against}${c.verdict === "possible" ? ", a possible change" : ""}`;
}

function MissingData({ bundle, days }: { bundle: ReviewBundle; days: number }) {
  const shown = bundle.days.slice(-days);
  const totals = new Map<GapCause, number>();
  for (const d of shown) for (const g of d.gaps) if (g.cause !== "after_data" && g.cause !== "clock_change") totals.set(g.cause, (totals.get(g.cause) ?? 0) + g.to - g.from);
  const open = bundle.labels.filter((l) => l.status !== "fixed").length;
  return (
    <Panel
      title="What this data leaves out"
      action={<LabelNote figure="gaps" labels={bundle.labels} />}
    >
      {totals.size === 0 ? (
        <p>No gaps longer than 15 minutes in these {days} days.</p>
      ) : (
        <dl className="space-y-2">
          {[...totals].sort((a, b) => b[1] - a[1]).map(([cause, minutes]) => (
            <div key={cause} className="flex items-baseline justify-between gap-4">
              <dt>{gapName[cause]}</dt>
              <dd className="figure-row font-semibold">{duration(minutes)}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="mt-4 border-t border-border pt-4">
        {open} data labels are wrong, missing or unchecked. Where one affects a figure, a “Check label” button beside it says how.{" "}
        <Link href="/data" className="font-semibold underline underline-offset-4">See data quality</Link>
      </p>
    </Panel>
  );
}
