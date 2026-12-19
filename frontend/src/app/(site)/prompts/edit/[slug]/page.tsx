import type { Metadata } from "next";
import { EditPromptForm } from "@/components/intel/PromptTools";
import { getPrompt } from "@/lib/intel";

export const metadata: Metadata = { title: "Edit your prompt", robots: { index: false } };

export default async function EditPrompt({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const p = await getPrompt(slug); // pending prompts are not public, so this may be empty
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Prompts</span>
        <h1>Edit your prompt</h1>
        <p className="s-lead">
          Use the edit token you were given when you submitted <code>{slug}</code>. Each edit adds a version, and an edited
          prompt waits for a moderator again before the new text appears.
        </p>
      </section>
      <EditPromptForm slug={slug} content={p?.content ?? ""} />
    </div>
  );
}
