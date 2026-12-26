import InsulinPage from "@/components/legacy/InsulinPage";
import { InsulinView } from "@/components/review/InsulinView";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page() {
  const bundle = await loadReview();
  return bundle ? <InsulinView bundle={bundle} /> : <InsulinPage />;
}
