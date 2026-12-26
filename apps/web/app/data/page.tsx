import { DataView } from "@/components/review/DataView";
import { NoReview } from "@/components/review/NoReview";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page() {
  const bundle = await loadReview();
  return bundle ? <DataView bundle={bundle} /> : <NoReview />;
}
