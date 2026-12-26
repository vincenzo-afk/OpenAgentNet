import type { Metadata } from "next";
import { FreeHubPage } from "@/components/intel/FreeHub";
import type { Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Free AI APIs, models and limits — InterAgent Protocol",
  description: "Free AI API providers with their models, published limits, sign-up links and whether a credit card is needed. Checked on official pages.",
  alternates: { canonical: "/free-apis" },
};

export default async function FreeApisPage({ searchParams }: { searchParams: Promise<Search> }) {
  return <FreeHubPage hub="api" params={await searchParams} />;
}
