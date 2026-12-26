import type { ReviewBundle } from "@/lib/review/types";

/** Says so on every page when the saved pump data predates the current labels. */
export function DataAge({ version }: { version: ReviewBundle["data_version"] }) {
  if (!version || version.saved === version.current) return null;
  return (
    <div role="note" className="border-b border-border bg-accent">
      <p className="mx-auto max-w-[1200px] px-4 py-2.5 sm:px-6">
        {version.relabelled ? (
          <>
            <strong className="font-semibold">The labels here are corrected.</strong> Carb ratio, correction
            factor and the other fields left out of the first download stay blank until the pump history is
            downloaded again.
          </>
        ) : (
          <>
            <strong className="font-semibold">This data was saved before the label corrections.</strong>{" "}
            It is in format {version.saved ?? "unknown"}, and the current one is {version.current}. Some event
            and bolus labels may be the old ones. Run <code>uv run python main.py upgrade</code>, then open the
            review again. Carb ratio and correction factor stay blank until the pump history is downloaded again.
          </>
        )}
      </p>
    </div>
  );
}
