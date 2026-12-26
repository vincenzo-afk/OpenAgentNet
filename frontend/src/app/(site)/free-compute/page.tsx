import type { Metadata } from "next";
import { FreeHubPage } from "@/components/intel/FreeHub";
import type { Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Free GPUs, notebooks and compute — InterAgent Protocol",
  description: "Free Colab-like notebooks, GPUs, CPUs, student and research programmes, with published quotas. Checked on official pages.",
  alternates: { canonical: "/free-compute" },
};

export default async function FreeComputePage({ searchParams }: { searchParams: Promise<Search> }) {
  return <FreeHubPage hub="compute" params={await searchParams} />;
}
