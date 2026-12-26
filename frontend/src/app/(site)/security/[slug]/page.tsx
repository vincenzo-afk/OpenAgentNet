import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { SecurityConsole } from "@/components/security/SecurityConsole";
import { day, getSecurityReport } from "@/lib/intel";
import { isView, VIEWS } from "@/lib/security";

const LABELS: Record<string, string> = {
  security_scanned: "Known advisories (OSV.dev)",
  integrity_checked: "Package integrity",
  install_tested: "Installation",
  execution_tested: "Execution in a sandbox",
  license_identified: "Licence identified",
};

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  return { title: `${isView(slug) ? VIEWS[slug][0] : "Security report"} — InterAgent Protocol`, robots: { index: false } };
}

export default async function SecurityDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  if (isView(slug))
    return (
      <div className="s-page">
        <section className="s-page-head">
          <span className="s-eyebrow">Security</span>
          <h1>{VIEWS[slug][0]}.</h1>
          <p className="s-lead">{VIEWS[slug][1]}</p>
        </section>
        <SecurityConsole key={slug} view={slug} />
      </div>
    );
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
