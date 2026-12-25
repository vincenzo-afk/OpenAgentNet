import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { day, getSecurityReport } from "@/lib/intel";

const LABELS: Record<string, string> = {
  security_scanned: "Known advisories (OSV.dev)",
  integrity_checked: "Package integrity",
  install_tested: "Installation",
  execution_tested: "Execution in a sandbox",
  license_identified: "Licence identified",
};

export const metadata: Metadata = { title: "Security report — OpenAgentNet", robots: { index: false } };

export default async function SecurityDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const r = await getSecurityReport(slug);
  if (r === null) notFound();
  if (!r) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Security report</span>
        <h1>{r.name}</h1>
        <p className="s-lead">{r.notice}</p>
      </section>
      <div className="s-itable-wrap">
        <table className="s-itable">
          <thead>
            <tr><th>Check</th><th>Result</th><th>What was checked</th><th>When</th></tr>
          </thead>
          <tbody>
            {r.checks.map((c) => (
              <tr key={c.key}>
                <td>{LABELS[c.key] ?? c.key}</td>
                <td>{c.state}</td>
                <td>{c.note ?? "—"}</td>
                <td>{c.checked_at ? day(c.checked_at) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p><Link href={`/r/${r.slug}`}>Back to {r.name}</Link></p>
    </div>
  );
}
