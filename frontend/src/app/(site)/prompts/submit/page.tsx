import type { Metadata } from "next";
import { SubmitForm } from "@/components/intel/PromptTools";
import { first, getPrompt, type Search } from "@/lib/intel";

export const metadata: Metadata = { title: "Submit a prompt — InterAgent Protocol", robots: { index: false } };

const CATEGORIES: [string, string][] = [
  ["general", "General-purpose"], ["system", "System prompts"], ["coding", "Coding"], ["debugging", "Debugging"],
  ["architecture", "Software architecture"], ["code-review", "Code review"], ["research", "Research"],
  ["academic", "Academic"], ["writing", "Writing"], ["content", "Content creation"], ["business", "Business"],
  ["productivity", "Productivity"], ["data-analysis", "Data analysis"], ["math", "Mathematical reasoning"],
  ["science", "Scientific research"], ["agents", "AI agents"], ["browser", "Browser automation"],
  ["tool-calling", "Tool calling"], ["rag", "RAG"], ["structured-output", "Structured output / JSON"],
  ["image", "Image generation"], ["video", "Video generation"], ["audio", "Audio and speech"], ["roles", "Role-based"],
  ["multi-agent", "Multi-agent"], ["evaluation", "Evaluation"], ["security-testing", "Security and prompt-injection testing"],
];

export default async function SubmitPrompt({ searchParams }: { searchParams: Promise<Search> }) {
  const fork = first((await searchParams).fork);
  const parent = fork ? await getPrompt(fork) : null;
  const initial: Record<string, string> = parent
    ? { title: `${parent.title} (fork)`, content: parent.content, category: parent.category, description: parent.description, forked_from: parent.slug }
    : { category: "general", license: "CC0-1.0", complexity: "basic" };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Prompts</span>
        <h1>{parent ? `Fork “${parent.title}”` : "Submit a prompt"}</h1>
        <p className="s-lead">
          Write variables as <code>{"{{name}}"}</code>. A moderator reads every prompt before it is published. Only submit
          prompts you wrote or may share under the licence you pick.
        </p>
      </section>
      <SubmitForm
        endpoint="/intel/submit/prompts"
        initial={initial}
        lists={["tags", "stated_models"]}
        done="Thanks. A moderator will review the prompt before it appears in the library."
        fields={[
          { key: "title", label: "Title", required: true },
          { key: "description", label: "What it does", type: "textarea" },
          { key: "content", label: "Prompt", type: "textarea", required: true },
          { key: "category", label: "Category", type: "select", options: CATEGORIES, required: true },
          { key: "complexity", label: "Complexity", type: "select", options: [["basic", "Basic"], ["intermediate", "Intermediate"], ["advanced", "Advanced"]], required: true },
          { key: "output_format", label: "Output format", type: "select", options: [["text", "Text"], ["markdown", "Markdown"], ["json", "JSON"], ["code", "Code"], ["image", "Image"], ["audio", "Audio"]] },
          { key: "tags", label: "Tags", hint: "Comma-separated" },
          { key: "stated_models", label: "Written for (models)", hint: "Optional, comma-separated. Shown as your statement." },
          { key: "usage", label: "How to use it", type: "textarea" },
          { key: "limitations", label: "Limitations", type: "textarea" },
          { key: "example_input", label: "Example input", type: "textarea" },
          { key: "example_output", label: "Example output", type: "textarea" },
          { key: "license", label: "Licence", type: "select", options: [["CC0-1.0", "CC0 (public domain)"], ["CC-BY-4.0", "CC BY 4.0"], ["MIT", "MIT"]], required: true },
          { key: "author", label: "Your name or handle", required: true },
          { key: "source_url", label: "Original source (https)", type: "url" },
          { key: "forked_from", label: "Forked from (slug)" },
        ]}
      />
    </div>
  );
}
