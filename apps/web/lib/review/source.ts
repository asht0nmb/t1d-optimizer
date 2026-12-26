import { headers } from "next/headers";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { isLoopbackHost, reviewMode } from "@/lib/review/mode";
import type { ReviewBundle } from "@/lib/review/types";

const DEMO_FILE = join(process.cwd(), "demo", "review.synthetic.json");
const SCHEMA_VERSION = 2;

/** The bundle for the current mode, or null when review mode is off. */
export async function loadReview(): Promise<ReviewBundle | null> {
  const mode = reviewMode();
  if (mode === "off") return null;
  // Checked here as well as in proxy.ts, which does not run for every path.
  if (mode === "personal" && !isLoopbackHost((await headers()).get("host"))) {
    throw new Error("This review is only available on this computer.");
  }
  const file = mode === "demo" ? DEMO_FILE : process.env.T1D_REVIEW_FILE!;
  const bundle = JSON.parse(await readFile(file, "utf8")) as ReviewBundle;
  if (bundle.schema_version !== SCHEMA_VERSION) {
    throw new Error(
      `This review file uses format ${bundle.schema_version}, and the dashboard reads format ${SCHEMA_VERSION}. Export it again with: uv run python main.py review`,
    );
  }
  // Demo mode has no login, so it must never serve anything but made-up data.
  if (mode === "demo" && bundle.origin !== "synthetic") {
    throw new Error("Demo mode can only show synthetic data.");
  }
  return bundle;
}
