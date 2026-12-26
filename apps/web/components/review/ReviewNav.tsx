"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ThemeToggle } from "@/components/ThemeToggle";
import { cn } from "@/lib/utils";

const links = [
  { href: "/", label: "Overview" },
  { href: "/day", label: "Day" },
  { href: "/patterns", label: "Patterns" },
  { href: "/insulin", label: "Insulin" },
  { href: "/findings", label: "Findings" },
  { href: "/data", label: "Data quality" },
];

export function ReviewNav({ origin }: { origin: "synthetic" | "personal" }) {
  const pathname = usePathname();
  return (
    <header className="border-b border-border bg-card">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center gap-x-8 gap-y-1 px-4 sm:px-6">
        <Link href="/" className="py-3 text-lg font-bold outline-none focus-visible:underline">
          T1D Engine
        </Link>
        <nav aria-label="Main" className="order-last -mx-2 flex w-full overflow-x-auto md:order-none md:w-auto">
          {links.map(({ href, label }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "whitespace-nowrap border-b-[3px] px-2.5 pb-2.5 pt-3 outline-none focus-visible:bg-accent",
                  active
                    ? "border-foreground font-semibold"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <span className="rounded border border-dashed border-input px-2 py-0.5 text-sm">
            {origin === "synthetic" ? "Synthetic data, not a real person" : "Your data, on this computer"}
          </span>
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
