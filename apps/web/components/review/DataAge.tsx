import type { ReviewBundle } from "@/lib/review/types";

/** Says so on every page when the saved pump data predates the current labels. */
export function DataAge({ version }: { version: ReviewBundle["data_version"] }) {
  if (!version || version.saved === version.current) return null;
  return (
    <div role="note" className="border-b border-border bg-accent">
      <p className="mx-auto max-w-[1200px] px-4 py-2.5 sm:px-6">
        <strong className="font-semibold">This data was saved before the label corrections.</strong>{" "}
        It is in format {version.saved ?? "unknown"}, and the current one is {version.current}. Some event and
        bolus labels may be the old ones. <code>uv run python main.py upgrade</code> corrects them in a new
        folder. Carb ratio and correction factor stay blank until the pump history is downloaded again.
      </p>
    </div>
  );
}
