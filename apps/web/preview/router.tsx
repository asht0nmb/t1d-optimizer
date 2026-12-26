/** Stand-ins for next/link and next/navigation, for a page with no server. */
import { useSyncExternalStore, type AnchorHTMLAttributes } from "react";

// Hosts of a single page accept only a plain #name, so a marked stretch of a
// day stays in memory and is lost on reload.
let query = "";
const listeners = new Set<() => void>();

const toHash = (path: string) => `#${path.replace(/^\//, "").replace(/\//g, "-")}`;

export function pathFromHash(hash: string): string {
  const day = /^#day-(\d{4}-\d{2}-\d{2})$/.exec(hash);
  if (day) return `/day/${day[1]}`;
  return /^#(day|patterns|insulin|findings|data)$/.test(hash) ? `/${hash.slice(1)}` : "/";
}

let current = pathFromHash(window.location.hash);

function show(href: string) {
  const [path, search = ""] = href.split("?");
  current = path;
  query = search;
  window.history.pushState(null, "", path === "/" ? "#overview" : toHash(path));
  listeners.forEach((l) => l());
  window.scrollTo(0, 0);
}

window.addEventListener("popstate", () => {
  current = pathFromHash(window.location.hash);
  query = "";
  listeners.forEach((l) => l());
});

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

export const useLocation = () => {
  const at = useSyncExternalStore(subscribe, () => `${current}?${query}`);
  const [path, search] = at.split("?");
  return { path, search };
};
export const usePathname = () => useLocation().path;
export const useRouter = () => ({ push: show });

export default function Link({ href, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  return (
    <a
      {...rest}
      href={toHash(href.split("?")[0])}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        show(href);
      }}
    />
  );
}
