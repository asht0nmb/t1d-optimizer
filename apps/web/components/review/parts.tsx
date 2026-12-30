"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { bandDefs } from "@/lib/review/bands";
import { pct } from "@/lib/review/format";
import type { Bands, FieldLabel, GapCause } from "@/lib/review/types";
import { cn } from "@/lib/utils";

/** Measured width of an element, so charts draw text at its true size. */
export function useWidth<T extends HTMLElement>(initial = 900) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => setWidth(Math.max(120, el.clientWidth));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Diagonal hatch means "no data here". Dots mean insulin was suspended, which is a known zero. */
export function HatchDefs({ id }: { id: string }) {
  return (
    <defs>
      <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <line x1="0" y1="0" x2="0" y2="6" stroke="var(--c-gap)" strokeWidth="1.6" />
      </pattern>
      <pattern id={`${id}dots`} width="7" height="7" patternUnits="userSpaceOnUse">
        <circle cx="3.5" cy="3.5" r="1.4" fill="hsl(var(--foreground))" fillOpacity="0.55" />
      </pattern>
    </defs>
  );
}

export function useHatch() {
  const id = `hatch${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  return { id, fill: `url(#${id})`, dots: `url(#${id}dots)` };
}

export function BandBar({
  bands,
  labels = false,
  className,
}: {
  bands: Bands | null;
  labels?: boolean;
  className?: string;
}) {
  if (!bands) return <p className="text-muted-foreground">No readings.</p>;
  const shown = bandDefs.filter((b) => bands[b.key] > 0);
  const name = bandDefs.map((b) => `${b.name} ${pct(bands[b.key])}`).join(", ");
  return (
    <div className={className}>
      <div role="img" aria-label={name} className={cn("flex w-full gap-[2px]", labels ? "h-7" : "h-2.5")}>
        {shown.map((b) => (
          <div
            key={b.key}
            title={`${b.name}: ${pct(bands[b.key])}`}
            className="min-w-[3px] first:rounded-l last:rounded-r"
            style={{ background: b.color, flex: `${bands[b.key]} 1 0` }}
          />
        ))}
      </div>
      {labels ? (
        <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">
          {bandDefs.map((b) => (
            <div key={b.key} className="flex items-baseline gap-2">
              <span aria-hidden="true" className="size-3 self-center rounded-sm" style={{ background: b.color }} />
              <dt className="text-muted-foreground">
                {b.name} <span className="text-sm">({b.range})</span>
              </dt>
              <dd className="font-semibold">{pct(bands[b.key])}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}

export function Panel({
  title,
  note,
  action,
  children,
  className,
}: {
  title: string;
  note?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("rounded-md border border-border bg-card p-4 sm:p-5", className)}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div className="max-w-[70ch]">
          <h2 className="text-xl font-semibold">{title}</h2>
          {note ? <p className="mt-1 text-muted-foreground">{note}</p> : null}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Period picker shared by the pages that summarize several days. */
export function WindowPicker({
  options,
  value,
  onChange,
}: {
  options: number[];
  value: number;
  onChange: (days: number) => void;
}) {
  return (
    <div role="group" aria-label="Period" className="flex rounded-md border border-input bg-card p-0.5">
      {options.map((d) => (
        <button
          key={d}
          type="button"
          aria-pressed={d === value}
          onClick={() => onChange(d)}
          className={cn(
            "rounded px-3 py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-ring",
            d === value ? "bg-primary font-semibold text-primary-foreground" : "hover:bg-accent",
          )}
        >
          {d} days
        </button>
      ))}
    </div>
  );
}

const statusWord = {
  wrong: "Label known to be wrong",
  missing: "Data was dropped",
  unchecked: "Label not checked yet",
  fixed: "Corrected",
} as const;

/**
 * Marks a figure that rests on a field whose label is wrong, missing or
 * unchecked, and says what that means when opened.
 */
export function LabelNote({ figure, labels }: { figure: string | string[]; labels: FieldLabel[] }) {
  const open = labels.filter((l) => l.status !== "fixed" && [figure].flat().some((f) => l.touches.includes(f)));
  const [shown, setShown] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  const close = useCallback((e: Event) => {
    if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setShown(false);
  }, []);
  useEffect(() => {
    if (!shown) return;
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [shown, close]);
  if (open.length === 0) return null;
  return (
    <span ref={box} className="relative inline-block font-normal">
      <button
        type="button"
        aria-expanded={shown}
        onClick={() => setShown((s) => !s)}
        className="rounded border border-dashed border-input px-1.5 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
      >
        Check label
      </button>
      {shown ? (
        <span
          role="note"
          className="absolute left-0 top-full z-20 mt-1 block w-72 max-w-[80vw] rounded-md border border-input bg-card p-3 text-base text-foreground shadow-lg"
        >
          {open.map((l) => (
            <span key={l.id} className="mb-3 block last:mb-0">
              <span className="block font-semibold">{l.title}</span>
              <span className="block text-sm text-muted-foreground">{statusWord[l.status]}</span>
              <span className="block">{l.note}</span>
            </span>
          ))}
        </span>
      ) : null}
    </span>
  );
}

export function Swatch({ color, hatch = false }: { color?: string; hatch?: boolean }) {
  const h = useHatch();
  return (
    <svg width="14" height="14" aria-hidden="true" className="inline-block shrink-0">
      {hatch ? <HatchDefs id={h.id} /> : null}
      <rect width="14" height="14" rx="2" fill={hatch ? h.fill : color} />
    </svg>
  );
}

export const gapOrder: GapCause[] = ["no_signal", "pump_off", "sensor_change"];
