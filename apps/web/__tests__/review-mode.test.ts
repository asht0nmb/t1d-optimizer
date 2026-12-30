import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { proxy } from "@/proxy";
import { isLoopbackHost, reviewMode } from "@/lib/review/mode";
import { loadReview } from "@/lib/review/source";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

let host = "localhost:3000";
vi.mock("next/headers", () => ({ headers: async () => new Headers({ host }) }));

afterEach(() => {
  vi.unstubAllEnvs();
  host = "localhost:3000";
});

const get = (from: string) => proxy(new NextRequest("http://localhost/data", { headers: { host: from } }));

describe("review mode", () => {
  it("is off unless asked for", () => {
    expect(reviewMode({})).toBe("off");
    expect(reviewMode({ T1D_DEMO: "0", T1D_REVIEW_FILE: "" })).toBe("off");
  });

  it("never serves a personal file from Vercel", () => {
    expect(reviewMode({ T1D_REVIEW_FILE: "/x.json" })).toBe("personal");
    expect(reviewMode({ T1D_REVIEW_FILE: "/x.json", VERCEL: "1" })).toBe("off");
    expect(reviewMode({ T1D_REVIEW_FILE: "/x.json", VERCEL_ENV: "preview" })).toBe("off");
  });

  it("never replaces the login on the production deployment", () => {
    expect(reviewMode({ T1D_DEMO: "1" })).toBe("demo");
    expect(reviewMode({ T1D_DEMO: "1", VERCEL_ENV: "production" })).toBe("off");
  });

  it("recognizes only this computer as loopback", () => {
    for (const h of ["localhost", "localhost:3000", "127.0.0.1:3000", "[::1]:3000"]) expect(isLoopbackHost(h), h).toBe(true);
    for (const h of [null, "", "192.168.1.4:3000", "localhost.evil.com", "evil.com", "127.0.0.1.evil.com"]) expect(isLoopbackHost(h), String(h)).toBe(false);
  });
});

describe("proxy in review mode", () => {
  it("serves a personal review to this computer only", async () => {
    vi.stubEnv("T1D_REVIEW_FILE", "/x.json");
    vi.stubEnv("VERCEL", undefined);
    vi.stubEnv("VERCEL_ENV", undefined);
    expect((await get("127.0.0.1:3000")).status).toBe(200);
    expect((await get("192.168.1.4:3000")).status).toBe(403);
    expect((await get("rebound.example.com")).status).toBe(403);
  });

  it("still sends visitors to login when review mode is off", async () => {
    vi.stubEnv("T1D_REVIEW_FILE", "");
    vi.stubEnv("T1D_DEMO", "");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "");
    expect((await get("localhost:3000")).status).toBe(307);
  });
});

describe("loadReview", () => {
  const file = (content: object) => {
    const p = join(mkdtempSync(join(tmpdir(), "review-")), "r.json");
    writeFileSync(p, JSON.stringify(content));
    return p;
  };

  it("reads the committed demo, which is synthetic", async () => {
    vi.stubEnv("T1D_REVIEW_FILE", "");
    vi.stubEnv("T1D_DEMO", "1");
    const bundle = await loadReview();
    expect(bundle?.origin).toBe("synthetic");
    expect(bundle?.days).toHaveLength(28);
  });

  it("refuses another host even when the proxy did not run", async () => {
    vi.stubEnv("T1D_REVIEW_FILE", file({ schema_version: 2, origin: "personal" }));
    vi.stubEnv("VERCEL", undefined);
    vi.stubEnv("VERCEL_ENV", undefined);
    expect((await loadReview())?.origin).toBe("personal");
    host = "rebound.example.com";
    await expect(loadReview()).rejects.toThrow(/only available on this computer/);
  });

  it("explains a file made by another version", async () => {
    vi.stubEnv("T1D_REVIEW_FILE", file({ schema_version: 99 }));
    vi.stubEnv("VERCEL", undefined);
    vi.stubEnv("VERCEL_ENV", undefined);
    await expect(loadReview()).rejects.toThrow(/Export it again/);
  });
});
