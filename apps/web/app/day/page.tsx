import { redirect } from "next/navigation";
import DayPicker from "@/components/legacy/DayPicker";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page() {
  const bundle = await loadReview();
  if (bundle) redirect(`/day/${bundle.period.end}`);
  return <DayPicker />;
}
