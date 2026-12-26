import { createRoot } from "react-dom/client";
import demo from "../demo/review.synthetic.json";
import { DataView } from "@/components/review/DataView";
import { DayView } from "@/components/review/DayView";
import { FindingsView } from "@/components/review/FindingsView";
import { InsulinView } from "@/components/review/InsulinView";
import { OverviewView } from "@/components/review/OverviewView";
import { PatternsView } from "@/components/review/PatternsView";
import { ReviewNav } from "@/components/review/ReviewNav";
import { ThemeProvider } from "@/components/ThemeProvider";
import { parseMark } from "@/lib/review/mark";
import type { ReviewBundle } from "@/lib/review/types";
import { useLocation } from "./router";
import "./preview.css";

const bundle = demo as unknown as ReviewBundle;

function Page() {
  const { path, search } = useLocation();
  const date = path.startsWith("/day/") ? path.slice(5) : path === "/day" ? bundle.period.end : null;
  if (date) return <DayView key={date} bundle={bundle} date={date} mark={parseMark(Object.fromEntries(new URLSearchParams(search)))} />;
  if (path === "/patterns") return <PatternsView bundle={bundle} />;
  if (path === "/insulin") return <InsulinView bundle={bundle} />;
  if (path === "/findings") return <FindingsView bundle={bundle} />;
  if (path === "/data") return <DataView bundle={bundle} />;
  return <OverviewView bundle={bundle} />;
}

// The page around this one may set a theme on the root element.
const root = document.documentElement;
const dark = window.matchMedia("(prefers-color-scheme: dark)");
const followTheme = () => root.classList.toggle("dark", root.dataset.theme ? root.dataset.theme === "dark" : dark.matches);
followTheme();
new MutationObserver(followTheme).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
dark.addEventListener("change", followTheme);

createRoot(document.getElementById("root")!).render(
  <ThemeProvider>
    <ReviewNav origin={bundle.origin} />
    <main className="mx-auto max-w-[1200px] overflow-x-clip px-4 py-8 sm:px-6"><Page /></main>
    <footer className="mx-auto max-w-[1200px] px-4 pb-10 text-sm text-muted-foreground sm:px-6">
      Observations about recorded data. Not medical advice, and not a basis for changing a dose or a pump setting.
    </footer>
  </ThemeProvider>,
);
