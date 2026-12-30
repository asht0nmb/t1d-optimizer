import Link from "next/link";

/** Shown on review-only pages when the app runs without a review file. */
export function NoReview() {
  return (
    <div className="max-w-[46rem] space-y-3">
      <h1 className="text-3xl font-bold">No review file is loaded</h1>
      <p>
        This page reads a review exported on your own computer. In the project folder, run{" "}
        <code className="rounded bg-muted px-1">uv run python main.py review --open</code>.
      </p>
      <p><Link href="/" className="font-semibold underline underline-offset-4">Back to the overview</Link></p>
    </div>
  );
}
