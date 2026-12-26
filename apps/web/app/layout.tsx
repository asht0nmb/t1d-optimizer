import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { AppNav } from "@/components/AppNav";
import { DataAge } from "@/components/review/DataAge";
import { ReviewNav } from "@/components/review/ReviewNav";
import { ThemeProvider, themeBootScript } from "@/components/ThemeProvider";
import { reviewMode } from "@/lib/review/mode";
import { loadReview } from "@/lib/review/source";

// Atkinson Hyperlegible was drawn by the Braille Institute for readers with
// low vision, which diabetes can cause. It also keeps 1, l, 0 and O apart.
const atkinson = localFont({
  src: "./fonts/AtkinsonHyperlegibleNext.woff2",
  weight: "200 800",
  display: "swap",
});

// The mode comes from the environment when a page is asked for, not when the
// site is built.
export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "T1D Engine",
  description: "Glucose and insulin review for one person's pump and sensor data",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const mode = reviewMode();
  // The page reports a file it can't read, so the frame around it stays quiet.
  const review = await loadReview().catch(() => null);
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* Applies the persisted/system theme before paint to avoid a flash. */}
        <script dangerouslySetInnerHTML={{ __html: themeBootScript }} />
      </head>
      <body className={`${atkinson.className} min-h-screen bg-background text-foreground`}>
        <ThemeProvider>
          {mode === "off" ? <AppNav /> : <ReviewNav origin={mode === "demo" ? "synthetic" : "personal"} />}
          <DataAge version={review?.data_version} />
          <main className="mx-auto max-w-[1200px] overflow-x-clip px-4 py-8 sm:px-6">{children}</main>
          <footer className="mx-auto max-w-[1200px] px-4 pb-10 text-sm text-muted-foreground sm:px-6">
            Observations about recorded data. Not medical advice, and not a basis for
            changing a dose or a pump setting.
          </footer>
        </ThemeProvider>
      </body>
    </html>
  );
}
