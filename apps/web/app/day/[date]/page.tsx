import DayPage from "@/components/legacy/DayPage";
import { DayView } from "@/components/review/DayView";
import { parseMark } from "@/lib/review/mark";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ date: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const bundle = await loadReview();
  if (!bundle) return <DayPage />;
  const { date } = await params;
  // The key drops a selected bolus when the day changes.
  return <DayView key={date} bundle={bundle} date={date} mark={parseMark(await searchParams)} />;
}
