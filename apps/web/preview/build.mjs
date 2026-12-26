// Builds the review pages and the synthetic demo into one HTML file.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { build } from "vite";

const here = dirname(fileURLToPath(import.meta.url));
const web = resolve(here, "..");
const out = join(here, "dist");
if (JSON.parse(readFileSync(join(web, "demo/review.synthetic.json"), "utf8")).origin !== "synthetic") {
  throw new Error("The preview can only hold synthetic data.");
}

const { output } = await build({
  root: here,
  configFile: false,
  logLevel: "warn",
  plugins: [react()],
  css: { postcss: web },
  resolve: {
    alias: {
      "next/link": join(here, "router.tsx"),
      "next/navigation": join(here, "router.tsx"),
      "@": web,
    },
  },
  build: { outDir: out, emptyOutDir: true, assetsInlineLimit: 1e8, cssCodeSplit: false, modulePreload: false },
});

let html = output.find((f) => f.fileName === "index.html").source;
const js = output.find((f) => f.type === "chunk").code.replace(/<\/script/g, "<\\/script");
const css = output.find((f) => f.fileName.endsWith(".css")).source;
html = html
  .replace(/<script type="module"[^>]*><\/script>/, "")
  .replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${css}</style>`)
  .replace("</body>", () => `<script type="module">${js}</script></body>`);
rmSync(out, { recursive: true });
mkdirSync(out);
writeFileSync(join(out, "index.html"), html);
console.log(`preview/dist/index.html, ${Math.round(html.length / 1024)} KB`);
