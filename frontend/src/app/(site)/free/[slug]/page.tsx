import { notFound, redirect } from "next/navigation";
import { FREE_BASE, getFreeEntry } from "@/lib/intel";

/** An address that works without knowing which hub an entry is in. */
export default async function FreeRedirect({ params }: { params: Promise<{ slug: string }> }) {
  const e = await getFreeEntry((await params).slug);
  if (!e) notFound();
  redirect(`${FREE_BASE[e.hub]}/${e.slug}`);
}
