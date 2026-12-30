import OverviewPage from "@/components/legacy/OverviewPage";
import { OverviewView } from "@/components/review/OverviewView";
import { loadReview } from "@/lib/review/source";

export const dynamic = "force-dynamic";

export default async function Page() {
  const bundle = await loadReview();
  return bundle ? <OverviewView bundle={bundle} /> : <OverviewPage />;
}
