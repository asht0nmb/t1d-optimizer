"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { HatchDefs, useHatch, useWidth } from "@/components/review/parts";
import { clock, clockTick, dayLabel, pct } from "@/lib/review/format";
import { areaTo, linear, linePath, readingAt, segments } from "@/lib/review/geometry";
import type { ReviewBundle, ReviewDay } from "@/lib/review/types";

const H = 54;
const TICKS = [0, 360, 720, 1080, 1440];

/**
 * One row per day on a shared 24-hour axis, newest first. Repeating habits
 * line up vertically, which a single long trace hides. Pointing at a time
 * reads that time across every day.
 */
export function DayStrips({ days, targets }: { days: ReviewDay[]; targets: ReviewBundle["targets"] }) {
  const [ref, width] = useWidth<HTMLDivElement>(820);
  const [minute, setMinute] = useState<number | null>(null);
  const x = useMemo(() => linear(0, 1440, 0, width), [width]);
  const rows = useMemo(() => [...days].reverse(), [days]);

  const across = useMemo(() => {
    if (minute === null) return null;
    const values = days
      .map((d) => readingAt(d.cgm, minute)?.[1])
      .filter((v): v is number => v !== undefined);
    if (values.length === 0) return `${clock(minute)}: no readings on any day`;
    return `${clock(minute)}: ${Math.min(...values)} to ${Math.max(...values)} mg/dL across ${values.length} of ${days.length} days`;
  }, [minute, days]);

  const grid = "grid grid-cols-[3.75rem_minmax(0,1fr)_3rem] items-center gap-x-2 sm:gap-x-3 sm:grid-cols-[6.5rem_minmax(0,1fr)_4rem]";

  return (
    <div>
      <p className="mb-2 min-h-6 text-muted-foreground" aria-live="off">
        {across ?? "Each row is one day. Point at a time to compare it across days, or open a row."}
      </p>
      <div className={`${grid} pb-1 text-sm text-muted-foreground`}>
        <span>Day</span>
        <div ref={ref} className="relative h-5">
          {TICKS.map((t, i) => width < 420 && i % 2 ? null : (
            <span
              key={t}
              className="absolute top-0 whitespace-nowrap"
              style={{ left: x(t), transform: i === 0 ? "none" : i === TICKS.length - 1 ? "translateX(-100%)" : "translateX(-50%)" }}
            >
              {clockTick(t)}
            </span>
          ))}
        </div>
        <span className="whitespace-nowrap text-right">In range</span>
      </div>
      <ol
        className="border-t border-border"
        onPointerMove={(e) => {
          const box = ref.current?.getBoundingClientRect();
          if (!box || e.clientX < box.left || e.clientX > box.right) return setMinute(null);
          setMinute(Math.round((((e.clientX - box.left) / box.width) * 1440) / 5) * 5);
        }}
        onPointerLeave={() => setMinute(null)}
      >
        {rows.map((day) => (
          <li key={day.date} className="border-b border-border">
            <Link
              href={`/day/${day.date}`}
              className={`${grid} outline-none hover:bg-muted focus-visible:bg-accent`}
              aria-label={`${dayLabel(day.date, "long")}. ${day.bands ? `${pct(day.bands.tir)} in range` : "No readings"}. ${pct(day.coverage_pct)} of readings present.`}
            >
              <span className="whitespace-nowrap leading-tight sm:pl-1">
                <span className={day.weekday.startsWith("S") ? "font-semibold" : undefined}>{day.weekday.slice(0, 3)}</span>{" "}
                <span className="block text-sm text-muted-foreground sm:inline sm:text-base">{dayLabel(day.date)}</span>
              </span>
              <Strip day={day} width={width} targets={targets} minute={minute} />
              <span className="figure-row pr-1 text-right font-semibold">{day.bands ? pct(day.bands.tir) : "None"}</span>
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Strip({
  day,
  width,
  targets,
  minute,
}: {
  day: ReviewDay;
  width: number;
  targets: ReviewBundle["targets"];
  minute: number | null;
}) {
  const hatch = useHatch();
  const x = linear(0, 1440, 0, width);
  const y = linear(40, 310, H - 3, 3);
  const segs = useMemo(() => segments(day.cgm), [day.cgm]);
  const top = y(targets.high);
  const floor = y(targets.low);
  const at = minute === null ? null : readingAt(day.cgm, minute);
  const clip = hatch.id;
  return (
    <svg width={width} height={H} aria-hidden="true" className="block">
      <HatchDefs id={hatch.id} />
      <clipPath id={`${clip}hi`}><rect x="0" y="0" width={width} height={top - 0.75} /></clipPath>
      <clipPath id={`${clip}vh`}><rect x="0" y="0" width={width} height={y(targets.very_high) - 0.75} /></clipPath>
      <clipPath id={`${clip}lo`}><rect x="0" y={floor + 0.75} width={width} height={H - floor} /></clipPath>
      <rect x="0" y={top} width={width} height={floor - top} fill="var(--c-target)" />
      {TICKS.slice(1, -1).map((t) => (
        <line key={t} x1={x(t)} x2={x(t)} y1="0" y2={H} stroke="var(--c-grid)" />
      ))}
      {day.gaps.map((g) => (
        <rect key={g.from} x={x(g.from)} y={top} width={Math.max(2, x(g.to) - x(g.from))} height={floor - top} fill={hatch.fill} />
      ))}
      {segs.map((s, i) => (
        <g key={i}>
          <path d={areaTo(s, targets.high, x, y)} fill="var(--c-high)" clipPath={`url(#${clip}hi)`} />
          <path d={areaTo(s, targets.very_high, x, y)} fill="var(--c-very-high)" clipPath={`url(#${clip}vh)`} />
          <path d={areaTo(s, targets.low, x, y)} fill="var(--c-low)" clipPath={`url(#${clip}lo)`} />
          <path d={linePath(s, x, y)} fill="none" stroke="var(--c-trace)" strokeWidth="1.25" strokeLinejoin="round" />
        </g>
      ))}
      {minute !== null ? <line x1={x(minute)} x2={x(minute)} y1="0" y2={H} stroke="hsl(var(--foreground))" strokeOpacity="0.55" /> : null}
      {at ? (
        <g>
          <circle cx={x(at[0])} cy={y(at[1])} r="3.5" fill="hsl(var(--foreground))" stroke="hsl(var(--card))" strokeWidth="2" />
          <text
            x={x(at[0]) + (at[0] > 1300 ? -8 : 8)}
            y={H / 2 + 5}
            textAnchor={at[0] > 1300 ? "end" : "start"}
            className="chart-note"
            fontWeight="700"
            stroke="hsl(var(--card))"
            strokeWidth="4"
            paintOrder="stroke"
          >
            {at[1]}
          </text>
        </g>
      ) : null}
    </svg>
  );
}
