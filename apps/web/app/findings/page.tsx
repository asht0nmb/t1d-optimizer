import { FindingsView } from "@/components/review/FindingsView";
import { NoReview } from "@/components/review/NoReview";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page() {
  const bundle = await loadReview();
  return bundle ? <FindingsView bundle={bundle} /> : <NoReview />;
}
