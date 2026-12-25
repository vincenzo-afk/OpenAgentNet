import { FreeEntryPage, freeEntryMetadata } from "@/components/intel/FreeHub";

type Props = { params: Promise<{ slug: string }> };

export const generateMetadata = async ({ params }: Props) => freeEntryMetadata("compute", (await params).slug);

export default async function FreeComputeEntryPage({ params }: Props) {
  return <FreeEntryPage hub="compute" slug={(await params).slug} />;
}
