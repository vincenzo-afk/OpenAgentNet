import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { SaveButton } from "@/components/intel/Tracking";
import { day, first, FREE_BASE, getFreeEntry, getFreeHub, pages, qs, searchFree, type FreeEntry, type Search } from "@/lib/intel";

const FILTERS: [string, string, "api" | "compute" | "both"][] = [
  ["access", "Kind of free", "both"],
  ["type", "What it is", "compute"],
  ["modality", "Works with", "api"],
  ["hardware", "Hardware", "compute"],
  ["gpu", "GPU model", "compute"],
  ["framework", "Framework", "both"],
  ["audience", "Made for", "both"],
  ["country", "Country named", "both"],
  ["card", "Credit card", "both"],
  ["status", "Status", "both"],
];
const NAMES = FILTERS.map(([k]) => k);
const yes = (v: boolean | null, y: string, n: string) => (v === null ? "Unknown" : v ? y : n);

export function FreeRow({ e }: { e: FreeEntry }) {
  const closed = e.status !== "active";
  const facts = [
    (e.hub === "api" ? e.modality_labels : e.type_labels.slice(0, 3)).join(", "),
    e.is_free && e.free_gpu === false && "GPUs cost extra",
    e.gpus.length > 0 && e.gpus.slice(0, 3).join(", "),
    e.card === false && "No credit card",
    e.signup === false && "No account needed",
    e.india === true && "Open to India",
    e.young && "New, little known",
  ].filter(Boolean) as string[];
  return (
    <li className="s-feed-item">
      <p className="s-item-top">
        <span>{e.provider}</span>
        <span>{e.verified ? `Checked ${day(e.checked_at)}` : "Not verified yet"}</span>
      </p>
      <h3 className="s-feed-title">
        <Link href={`${FREE_BASE[e.hub]}/${e.slug}`}>{e.name}</Link>{" "}
        <span className={`s-free-tag${e.is_free ? " is-free" : ""}`}>{closed ? e.status_label : e.access_label}</span>
      </h3>
      <SaveButton mark kind="free" slug={e.slug} title={e.name} />
      <p className="s-item-text">{e.summary}</p>
      {e.free && !closed && (
        <p className="s-item-sub">
          <strong>{e.is_free ? "Free: " : "Offer: "}</strong>
          {e.free}
        </p>
      )}
      {facts.length > 0 && (
        <div className="s-res-meta s-item-facts">
          {facts.map((f) => (
            <span key={f}>{f}</span>
          ))}
        </div>
      )}
    </li>
  );
}

/** What the two hubs have for a site-wide search. Nothing at all when they have nothing. */
export async function FreeMatches({ q }: { q: string }) {
  const found = await searchFree(q);
  if (!found?.items.length) return null;
  return (
    <section className="s-res-section" aria-labelledby="free-matches">
      <h2 id="free-matches">From the free hubs</h2>
      <ul className="s-feed s-free-list">
        {found.items.map((e) => (
          <FreeRow key={e.slug} e={e} />
        ))}
      </ul>
      <p className="s-note">
        {found.hubs.map(({ hub, count }) => (
          <Link key={hub} href={FREE_BASE[hub]} className="s-link">
            {TEXT[hub].eyebrow} ({count} {count === 1 ? "match" : "matches"})
          </Link>
        ))}
      </p>
    </section>
  );
}

const TEXT = {
  api: {
    eyebrow: "Free API hub",
    title: "Call a model without paying.",
    noun: "APIs",
    placeholder: "Provider, model or task, such as Llama or speech",
    other: ["Free compute hub", "Looking for a GPU or a notebook instead?"],
  },
  compute: {
    eyebrow: "Free compute hub",
    title: "Find a machine that costs nothing.",
    noun: "services",
    placeholder: "Service, GPU or framework, such as T4 or JAX",
    other: ["Free API hub", "Only want to call a model?"],
  },
} as const;

export async function FreeHubPage({ hub, params }: { hub: "api" | "compute"; params: Search }) {
  const data = await getFreeHub(hub, qs(params, ["q", "want", "sort", "page", ...NAMES]));
  if (!data) return <Unavailable />;
  const base = FREE_BASE[hub];
  const t = TEXT[hub];
  const s = data.summary;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">{t.eyebrow}</span>
        <h1>{t.title}</h1>
        <p className="s-lead">
          {s.all} {t.noun}, {s.lasting} of them free without an end date. Limits come from each provider&apos;s own pages and can
          change, so follow the official link before you depend on one. Trials are marked as trials, and what a provider does not
          say is shown as unknown. {t.other[1]} See the{" "}
          <Link href={FREE_BASE[hub === "api" ? "compute" : "api"]} className="s-link">
            {t.other[0].toLowerCase().replace("api", "API")}
          </Link>
          .
        </p>
        <SearchForm base={base} params={params} placeholder={t.placeholder} keep={["want", ...NAMES]} />
      </section>
      <Chips
        look="tabs"
        base={base}
        params={params}
        name="want"
        label="What do you need?"
        allLabel="Everything"
        options={data.questions.filter((x) => x.count > 0).map((x) => [x.value, `${x.label} (${x.count})`])}
      />
      <Browse
        base={base}
        params={params}
        names={NAMES}
        keep={["q", "want", "sort"]}
        filters={FILTERS.filter(([k, , where]) => (where === hub || where === "both") && data.facets[k]?.length > 0).map(([k, label]) => (
          <Chips
            key={k}
            base={base}
            params={params}
            name={k}
            label={label}
            options={data.facets[k].map((f) => [f.value, `${f.label} (${f.count})`])}
          />
        ))}
      >
        <ResultsBar total={data.total} noun={t.noun}>
          <Chips
            look="sort"
            base={base}
            params={params}
            name="sort"
            label="Order"
            allLabel="Free first"
            options={[["checked", "Recently checked"], ["type", "Type"], ["name", "Name"]]}
          />
        </ResultsBar>
        {data.items.length ? (
          <ul className="s-feed s-free-list">
            {data.items.map((e) => (
              <FreeRow key={e.slug} e={e} />
            ))}
          </ul>
        ) : (
          <p className="s-empty">Nothing matches {first(params.q) ? "these words and filters" : "these filters"}. Remove one to see more.</p>
        )}
        <Pager base={base} params={params} page={data.page} pages={pages(data)} />
      </Browse>
      <p className="s-note">
        Know one that is missing?{" "}
        <Link href="/explore/submit" className="s-link">
          Suggest it
        </Link>
        . A person reviews it before it appears.
      </p>
    </div>
  );
}

export async function FreeEntryPage({ hub, slug }: { hub: "api" | "compute"; slug: string }) {
  const e = await getFreeEntry(slug);
  if (e === undefined) return <Unavailable />;
  if (!e || e.hub !== hub) notFound();
  const base = FREE_BASE[hub];
  const compute = hub === "compute";
  const facts: [string, string][] = [
    ["Access", e.access_label],
    ["Status", e.status_label],
    ["Credit card", yes(e.card, "Needed", "Not needed")],
    ["Account", yes(e.signup, "Needed", "Not needed")],
    ["Who can use it", e.eligibility || "Unknown"],
    ["Where", e.regions || "Unknown"],
    ["Open to India", yes(e.india, "Yes", "No")],
    ...((compute
      ? [
          ["GPU time free", e.hardware.includes("GPU") ? yes(e.free_gpu, "Yes", "No") : "No GPUs"],
          ["Hardware", e.hardware.join(", ") || "Unknown"],
          ["GPU", e.gpus.join(", ") || (e.hardware.includes("GPU") ? "Model not stated" : "None listed")],
          ["Processor", e.cpu || "Unknown"],
          ["Memory", e.memory || "Unknown"],
          ["Storage", e.storage || "Unknown"],
          ["Session length", e.runtime || "Unknown"],
        ]
      : [["Works with", e.modality_labels.join(", ") || "Unknown"]]) as [string, string][]),
  ];
  const lists = [
    ["Models", e.models],
    ["Frameworks", e.frameworks],
  ].filter(([, v]) => v.length) as [string, string[]][];
  const links = (
    [
      ["Get access", e.signup_url],
      ["Documentation", e.docs_url],
      ["Pricing and limits", e.pricing_url],
    ] as [string, string | null][]
  ).filter(([, u]) => u && u !== e.official_url) as [string, string][];
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href={base}>{TEXT[hub].eyebrow}</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{e.type_labels.join(" · ")}</span>
        <h1>{e.name}</h1>
        <p className="s-lead">
          {e.summary} By {e.provider}.
        </p>
        <div className="s-toolbar">
          <a className="s-btn" href={e.official_url} rel="noopener noreferrer" target="_blank">
            Official page
          </a>
          {links.map(([label, u]) => (
            <a key={label} className="s-btn s-btn-ghost" href={u} rel="noopener noreferrer" target="_blank">
              {label}
            </a>
          ))}
          <SaveButton kind="free" slug={e.slug} title={e.name} />
        </div>
      </section>
      {e.status !== "active" && (
        <p className="s-warn" role="note">
          <strong>{e.status_label}.</strong> {e.note || "Kept here so you know what happened to it."}
        </p>
      )}
      {e.young && (
        <p className="s-warn" role="note">
          <strong>New and little known.</strong> These details rest only on the provider&apos;s own claims. Do not send private data or
          rely on it before you have checked who runs it.
        </p>
      )}
      <section className="s-res-section">
        <h2>{e.is_free ? "What is free" : "What the offer is"}</h2>
        <p className="s-prose">{e.free || "The provider's pages do not say clearly what is free."}</p>
        {e.limits.length > 0 && (
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>Limit</th>
                  <th>Published figure</th>
                </tr>
              </thead>
              <tbody>
                {e.limits.map((l) => (
                  <tr key={l.label}>
                    <td>{l.label}</td>
                    <td>{l.value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {e.note && e.status === "active" && <p className="s-note">{e.note}</p>}
      </section>
      <section className="s-res-section">
        <h2>Key facts</h2>
        <dl className="s-facts s-free-facts">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </section>
      {lists.map(([title, items]) => (
        <section key={title} className="s-res-section">
          <h2>{title}</h2>
          <div className="s-tags">
            {items.map((m) => (
              <Link key={m} href={`${base}?q=${encodeURIComponent(m)}`} rel="nofollow">
                {m}
              </Link>
            ))}
          </div>
        </section>
      ))}
      <section className="s-res-section">
        <h2>Where this comes from</h2>
        <p className="s-prose">
          {e.verified
            ? `Read on the provider's own pages on ${day(e.checked_at)}.`
            : "The free offer has not been confirmed on an official page yet."}{" "}
          {e.check_due && "That is more than three months ago, so look at the official page first."}
        </p>
        <ul className="s-free-sources">
          {e.sources.map((u) => (
            <li key={u}>
              <a className="s-link" href={u} rel="noopener noreferrer" target="_blank">
                {u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}
              </a>
            </li>
          ))}
        </ul>
        <p className="s-note">
          Something changed?{" "}
          <Link className="s-link" href={`/explore/submit?kind=correction&slug=free:${e.slug}`}>
            Report incorrect information
          </Link>
        </p>
      </section>
      {e.similar.length > 0 && (
        <section className="s-res-section">
          <h2>Similar services</h2>
          <ul className="s-feed">
            {e.similar.map((x) => (
              <FreeRow key={x.slug} e={x} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export async function freeEntryMetadata(hub: "api" | "compute", slug: string) {
  const e = await getFreeEntry(slug);
  if (!e || e.hub !== hub) return { title: "Not found — OpenAgentNet", robots: { index: false } };
  return {
    title: `${e.name}: ${e.is_free ? "free limits" : "access and limits"} — OpenAgentNet`,
    description: `${e.summary} ${e.free || ""}`.slice(0, 200),
    alternates: { canonical: `${FREE_BASE[hub]}/${slug}` },
  };
}
