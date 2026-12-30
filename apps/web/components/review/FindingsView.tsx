"use client";

import Link from "next/link";
import { useState } from "react";
import { Panel } from "@/components/review/parts";
import { clock, dayLabel, exampleHref, localPoint } from "@/lib/review/format";
import type { Finding, FindingsDoc, ReviewBundle } from "@/lib/review/types";

const none = "No findings have been written for this review yet.";

const sentence = (s: string) => {
  const words = s.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

/** The checked text for a finding, or its plain summary when there is none. */
function words(doc: FindingsDoc, f: Finding): string {
  return doc.narrative?.items.find((i) => i.finding_id === f.id)?.text ?? f.summary;
}

export function FindingSummary({ bundle }: { bundle: ReviewBundle }) {
  const doc = bundle.findings;
  return (
    <Panel title="What stands out">
      {!doc ? <p>{none}</p> : doc.findings.length === 0 ? (
        <p>No pattern repeated often enough to report.</p>
      ) : (
        <ul className="divide-y divide-border">
          {doc.findings.slice(0, 3).map((f) => (
            <li key={f.id} className="py-3 first:pt-0">
              <h3 className="text-lg font-semibold">{f.title}</h3>
              <p className="mt-0.5 max-w-[70ch]">{words(doc, f)}</p>
            </li>
          ))}
        </ul>
      )}
      {doc && doc.findings.length > 0 ? (
        <Link href="/findings" className="mt-2 inline-block font-semibold underline underline-offset-4">
          See all {doc.findings.length} findings and their evidence
        </Link>
      ) : null}
    </Panel>
  );
}

export function FindingsView({ bundle }: { bundle: ReviewBundle }) {
  const doc = bundle.findings;
  return (
    <div className="space-y-6">
      <div className="max-w-[46rem]">
        <h1 className="text-3xl font-bold sm:text-4xl">Findings</h1>
        <p className="mt-2 text-lg text-muted-foreground">
          {doc?.narrative?.overview ?? `Repeating patterns between ${dayLabel(bundle.period.start)} and ${dayLabel(bundle.period.end)}.`}
        </p>
      </div>
      {!doc ? <Panel title="Nothing to show yet"><p>{none} Export the review again once the insights package is installed.</p></Panel> : (
        <>
          {doc.data_quality?.notes.map((n) => <p key={n} className="max-w-[70ch]">{n}</p>)}
          {doc.findings.length === 0 ? <Panel title="No repeating patterns"><p>No pattern repeated often enough to report.</p></Panel> : null}
          {doc.findings.map((f) => <FindingCard key={f.id} finding={f} doc={doc} timeZone={bundle.timezone} />)}
          {doc.changes ? <Changes changes={doc.changes} /> : null}
          <Unreported
            title="Checked, and not consistent enough to report"
            note="There were enough days to look, unlike the next list."
            rows={doc.checked_not_reported ?? []}
          />
          <Unreported
            title="Not enough data to check"
            note="These could not be judged either way."
            rows={doc.not_enough_data}
          />
          <p className="max-w-[70ch] text-muted-foreground">
            {doc.narrative
              ? doc.narrative.author === "template"
                ? "The wording comes from fixed templates, not a language model."
                : `The wording was written by ${doc.narrative.author} and checked against the figures.`
              : null}{" "}
            {doc.narrative && doc.narrative.withheld_count > 0
              ? `${doc.narrative.withheld_count} ${doc.narrative.withheld_count === 1 ? "sentence was" : "sentences were"} replaced with a template because the wording could not be checked against the data.`
              : null}
          </p>
        </>
      )}
    </div>
  );
}

function Changes({ changes }: { changes: NonNullable<FindingsDoc["changes"]> }) {
  const moved = changes.items.filter((c) => c.verdict === "clear" || c.verdict === "possible");
  const rest = changes.items.filter((c) => !moved.includes(c));
  return (
    <Panel title={`Compared with the ${changes.days} days before`} note="A change says that a number moved, not why.">
      {moved.length > 0 ? (
        <ul className="max-w-[70ch] space-y-2">{moved.map((c) => <li key={c.id}>{c.text}</li>)}</ul>
      ) : <p>No clear change in any of the main numbers.</p>}
      {rest.length > 0 ? (
        <details className="mt-3">
          <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">Numbers with no clear difference ({rest.length})</summary>
          <ul className="mt-2 max-w-[70ch] space-y-2">{rest.map((c) => <li key={c.id}>{c.text}</li>)}</ul>
        </details>
      ) : null}
      {changes.cautions.map((c) => <p key={c} className="mt-3 max-w-[70ch] text-muted-foreground">{c}</p>)}
    </Panel>
  );
}

/** Questions without a finding. One reason shared by several is said once. */
function Unreported({ title, note, rows }: { title: string; note: string; rows: { id: string; title?: string; reason: string }[] }) {
  if (rows.length === 0) return null;
  const name = (r: { id: string; title?: string }) => r.title ?? sentence(r.id.replace(".", ", "));
  const shared = rows.filter((r) => rows.filter((o) => o.reason === r.reason).length > 1);
  const own = rows.filter((r) => !shared.includes(r));
  return (
    <Panel title={title} note={note}>
      <dl className="max-w-[70ch] space-y-3">
        {own.map((r) => (
          <div key={r.id}>
            <dt className="font-semibold">{name(r)}</dt>
            <dd>{r.reason}</dd>
          </div>
        ))}
        {[...new Set(shared.map((r) => r.reason))].map((reason) => (
          <div key={reason}>
            <dt className="font-semibold">{shared.filter((r) => r.reason === reason).map((r, i) => (i ? name(r).charAt(0).toLowerCase() + name(r).slice(1) : name(r))).join(", ")}</dt>
            <dd>{reason}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

function FindingCard({ finding: f, doc, timeZone }: { finding: Finding; doc: FindingsDoc; timeZone: string }) {
  const [all, setAll] = useState(false);
  const facts = f.fact_ids.map((id) => [id, doc.facts[id]] as const).filter(([, x]) => x);
  const examples = all ? f.examples : f.examples.slice(0, 4);
  return (
    <Panel title={f.title} action={<span className="text-muted-foreground">Evidence: {sentence(f.strength).toLowerCase()}</span>}>
      <p className="max-w-[70ch] text-lg">{words(doc, f)}</p>
      {f.settings_in_effect ? <p className="mt-3 max-w-[70ch]">{f.settings_in_effect}</p> : null}
      {f.caveats.length > 0 ? (
        <ul className="mt-3 max-w-[70ch] list-disc space-y-1 pl-5 text-muted-foreground">
          {f.caveats.map((c) => <li key={c}>{c}</li>)}
        </ul>
      ) : null}
      {f.examples.length > 0 ? (
        <div className="mt-4">
          <h3 className="font-semibold">See it on the chart</h3>
          <ul className="mt-2 flex flex-wrap gap-2">
            {examples.map((e) => {
              const at = localPoint(e.start, timeZone);
              return (
                <li key={e.start}>
                  <Link
                    href={exampleHref(e.start, e.end, timeZone)}
                    title={e.note ?? undefined}
                    className="block rounded-md border border-input px-3 py-1.5 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {dayLabel(at.date, "weekday")}, {clock(at.minute)}
                  </Link>
                </li>
              );
            })}
            {f.examples.length > 4 ? (
              <li>
                <button type="button" onClick={() => setAll((v) => !v)} className="rounded-md px-3 py-1.5 underline underline-offset-4 outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  {all ? "Show fewer" : `Show ${f.examples.length - 4} more`}
                </button>
              </li>
            ) : null}
          </ul>
        </div>
      ) : null}
      {facts.length > 0 ? (
        <details className="mt-4 border-t border-border pt-3">
          <summary className="cursor-pointer font-semibold outline-none focus-visible:underline">Where the numbers come from</summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left">
              <thead className="text-muted-foreground">
                <tr className="border-b border-border">
                  <th className="py-1.5 pr-4 font-normal">Figure</th>
                  <th className="py-1.5 pr-4 text-right font-normal">Value</th>
                  <th className="py-1.5 pr-4 text-right font-normal">Based on</th>
                  <th className="py-1.5 font-normal">How it was measured</th>
                </tr>
              </thead>
              <tbody>
                {facts.map(([id, x]) => (
                  <tr key={id} className="border-b border-border align-top">
                    <td className="py-1.5 pr-4">{x.label}</td>
                    <td className="figure-row whitespace-nowrap py-1.5 pr-4 text-right font-semibold">{x.display}</td>
                    <td className="figure-row py-1.5 pr-4 text-right">{x.n === null ? "Not given" : `${x.n} ${x.n_unit ?? ""}`}</td>
                    <td className="py-1.5 text-muted-foreground">{x.method ?? x.source ?? "Not given"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </Panel>
  );
}
