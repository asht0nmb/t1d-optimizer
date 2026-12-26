/**
 * Where the review pages get their data.
 *
 *   demo      T1D_DEMO=1. The synthetic bundle committed to the repo.
 *   personal  T1D_REVIEW_FILE=<path>. A bundle exported on this computer.
 *   off       Neither. The hosted app keeps its Supabase pages and login.
 *
 * Both review modes skip the login, so each has a hard limit. Demo mode can
 * only read synthetic data and refuses to run on the production deployment.
 * Personal mode refuses to run on Vercel at all, and proxy.ts answers only
 * requests addressed to this computer.
 */
export type ReviewMode = "demo" | "personal" | "off";

type Env = Record<string, string | undefined>;

export function reviewMode(env: Env = process.env): ReviewMode {
  if (env.T1D_REVIEW_FILE && !env.VERCEL && !env.VERCEL_ENV) return "personal";
  if (env.T1D_DEMO === "1" && env.VERCEL_ENV !== "production") return "demo";
  return "off";
}

/** True for localhost, 127.0.0.1 and ::1, with or without a port. */
export function isLoopbackHost(host: string | null): boolean {
  if (!host) return false;
  return /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i.test(host);
}
