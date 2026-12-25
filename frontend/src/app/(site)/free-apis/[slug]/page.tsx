import { FreeEntryPage, freeEntryMetadata } from "@/components/intel/FreeHub";

type Props = { params: Promise<{ slug: string }> };

export const generateMetadata = async ({ params }: Props) => freeEntryMetadata("api", (await params).slug);

export default async function FreeApisEntryPage({ params }: Props) {
  return <FreeEntryPage hub="api" slug={(await params).slug} />;
}
