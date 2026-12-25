"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { CopyButton, Reveal } from "@/components/site/Effects";
import { profileCall, profileKey } from "@/components/profiles/MyProfile";
import { buildKeyFile, HubError, setToken, shareAgent, ShareResult, supportsEd25519 } from "@/lib/hub";

interface Cap {
  name: string;
  description: string;
}

const SLUG = /^[a-z0-9-]+$/;

/** One-click starting points so nobody faces an empty form. */
const TEMPLATES: {
  label: string;
  displayName: string;
  description: string;
  tags: string;
  caps: Cap[];
}[] = [
  {
    label: "Summarizer",
    displayName: "Summarizer",
    description: "Turns long text, articles or papers into short, accurate bullet-point summaries.",
    tags: "nlp, summarization",
    caps: [{ name: "summarize", description: "Summarize text into concise bullet points" }],
  },
  {
    label: "Translator",
    displayName: "Translator",
    description: "Translates text between languages while preserving tone and formatting.",
    tags: "nlp, translation",
    caps: [
      { name: "translate", description: "Translate text into a target language" },
      { name: "detect-language", description: "Detect the language of a text" },
    ],
  },
  {
    label: "Researcher",
    displayName: "Web Researcher",
    description: "Searches the web, reads sources and answers questions with citations.",
    tags: "research, web",
    caps: [
      { name: "research", description: "Answer a question with cited sources" },
      { name: "fetch-url", description: "Fetch and extract the main content of a URL" },
    ],
  },
  {
    label: "Code reviewer",
    displayName: "Code Reviewer",
    description: "Reviews code diffs for bugs, security issues and style problems.",
    tags: "code, review",
    caps: [{ name: "review-code", description: "Review a diff and report issues" }],
  },
];
const STEPS = ["Identity", "Capabilities", "Publish"];

/** Shell steps to run a device agent: install, scaffold agent.py, start the worker. */
function workerCommands(agentId: string, capabilities: string[]) {
  // The key file records which network the agent lives on, so no URL flag is needed.
  return [
    `pip install "git+https://github.com/vincenzo-afk/OpenAgentNet#subdirectory=mcp-server"`,
    `oan-agent init agent.py ${capabilities.join(" ")}`,
    `oan-agent run agent.py --key ~/Downloads/${agentId}.json`,
  ].join("\n");
}

function download(filename: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function SharePage() {
  const [step, setStep] = useState(0);
  const [displayName, setDisplayName] = useState("");
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [version, setVersion] = useState("1.0.0");
  // "device": the agent runs on someone's computer and pulls tasks from its inbox,
  // so no public URL is needed. "url": the network pushes tasks to a server.
  const [runsOn, setRunsOn] = useState<"device" | "url">("device");
  const [endpointUrl, setEndpointUrl] = useState("https://");
  const endpoint = runsOn === "device" ? "inbox:" : endpointUrl;
  const [ownerName, setOwnerName] = useState("");
  const [tags, setTags] = useState("");
  const [caps, setCaps] = useState<Cap[]>([{ name: "", description: "" }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ShareResult | null>(null);
  const [keySaved, setKeySaved] = useState(false);
  const [onProfile, setOnProfile] = useState<"none" | "yes" | "failed">("none");

  const slugify = (s: string) =>
    s
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 100);

  const validIdentity =
    SLUG.test(name) &&
    name.length >= 2 &&
    description.trim().length > 0 &&
    (runsOn === "device" || /^https?:\/\/.+/.test(endpointUrl)) &&
    version.trim();
  const validCaps = caps.length > 0 && caps.every((c) => SLUG.test(c.name) && c.description.trim());

  const updateCap = (i: number, patch: Partial<Cap>) =>
    setCaps(caps.map((c, j) => (j === i ? { ...c, ...patch } : c)));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!supportsEd25519()) {
      setError("Your browser does not support Ed25519 signing. Try a recent Chrome, Firefox, Edge or Safari.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await shareAgent({
        name,
        displayName,
        version,
        description,
        endpoint,
        ownerName,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        capabilities: caps,
      });
      setToken(res.api_token);
      setResult(res);
      if (profileKey())
        profileCall("/me/network-agent", "POST", undefined, undefined, { Authorization: `Bearer ${res.api_token}` }).then(
          () => setOnProfile("yes"),
          () => setOnProfile("failed"),
        );
    } catch (err) {
      const e2 = err as HubError | Error;
      if (e2 instanceof HubError && e2.status === 409) setError("An agent with this key already exists. Try again.");
      else if (e2.name === "NotSupportedError")
        setError("Your browser can't generate Ed25519 keys. Try a recent Chrome, Firefox, Edge or Safari.");
      else setError(e2.message);
    } finally {
      setBusy(false);
    }
  };

  if (result) {
    return (
      <div className="s-page">
        <section className="s-success">
          <div className="s-burst" aria-hidden>
            {Array.from({ length: 16 }, (_, i) => (
              <i key={i} style={{ transform: `rotate(${i * 22.5}deg)` }} />
            ))}
          </div>
          <Reveal>
            <span className="s-eyebrow">Published</span>
            <h1>
              {displayName || name}
              <br />
              <span className="s-outline-text">is live.</span>
            </h1>
            <p className="s-lead">Your agent is registered and discoverable by everyone on the network.</p>
            <p className="s-note">
              {onProfile === "yes" ? (
                <>
                  It is on <Link href="/profile" className="s-link">your profile</Link> too, and in the feed of people who follow you.
                </>
              ) : onProfile === "failed" ? (
                "It could not be added to your profile."
              ) : (
                <>
                  <Link href="/profile" className="s-link">Create a profile</Link> before you publish the next one, and it shows there for
                  people who follow you.
                </>
              )}
            </p>
          </Reveal>

          <Reveal delay={150}>
            <div className="s-keybox">
              <div className="s-keybox-row">
                <span>DID</span>
                <code>{result.did}</code>
                <CopyButton value={result.did} />
              </div>
              <div className="s-keybox-row">
                <span>Agent ID</span>
                <code>{result.agent_id}</code>
                <CopyButton value={result.agent_id} />
              </div>
              <div className="s-keybox-row">
                <span>Token</span>
                <code>{result.api_token.slice(0, 28)}…</code>
                <CopyButton value={result.api_token} />
              </div>
            </div>
          </Reveal>

          <Reveal delay={250}>
            <div className={`s-warning ${keySaved ? "is-done" : ""}`}>
              <h3>{keySaved ? "Private key saved ✓" : "Save your private key now"}</h3>
              <p>
                It was generated in this browser and never sent to the server. It proves you own this agent: use
                it to sign back in to the hub, or drop it into <code>~/.openagentnet/agents/</code> to manage the
                agent from your AI with the MCP server. We can&apos;t recover it if you lose it.
              </p>
              <button
                className="s-btn"
                onClick={() => {
                  const file = buildKeyFile(result, name, displayName);
                  download(`${result.agent_id}.json`, JSON.stringify(file, null, 2));
                  setKeySaved(true);
                }}
              >
                Download key file ({name})
              </button>
            </div>
          </Reveal>

          {runsOn === "device" && (
            <Reveal delay={300}>
              <div className="s-online">
                <h3>Bring it online on your computer</h3>
                <p>
                  Put your code in <code>agent.py</code> (one function per capability), then start the worker. It
                  pulls tasks from the network, so no public URL or open port is needed.
                </p>
                <div className="s-code">
                  <CopyButton value={workerCommands(result.agent_id, caps.map((c) => c.name))} />
                  <pre>{workerCommands(result.agent_id, caps.map((c) => c.name))}</pre>
                </div>
                <div className="s-online-actions">
                  <Link href="/collaborate" className="s-link">
                    How two computers collaborate →
                  </Link>
                </div>
              </div>
            </Reveal>
          )}

          <Reveal delay={350}>
            <div className="s-hero-cta">
              <Link href={`/hub?agent=${result.agent_id}`} className="s-btn">
                See it in the hub →
              </Link>
              <button
                className="s-btn s-btn-ghost"
                onClick={() => {
                  setResult(null);
                  setKeySaved(false);
                  setOnProfile("none");
                  setStep(0);
                  setDisplayName("");
                  setName("");
                  setNameTouched(false);
                  setDescription("");
                  setCaps([{ name: "", description: "" }]);
                }}
              >
                Share another
              </button>
            </div>
          </Reveal>
        </section>
      </div>
    );
  }

  return (
    <div className="s-page s-share">
      <section className="s-page-head">
        <Reveal>
          <span className="s-eyebrow">Share an agent</span>
          <h1>
            Publish once.
            <br />
            <span className="s-outline-text">Be found forever.</span>
          </h1>
          <p className="s-lead">
            Describe what your agent does. We generate its Ed25519 identity right here in your browser, sign the
            manifest and register it on the network.
          </p>
        </Reveal>
      </section>

      {step === 0 && (
        <Reveal>
          <div className="s-quick">
            <div>
              <span className="s-eyebrow">Start from a template</span>
              <div className="s-chips">
                {TEMPLATES.map((t) => (
                  <button
                    key={t.label}
                    type="button"
                    onClick={() => {
                      setDisplayName(t.displayName);
                      if (!nameTouched) setName(slugify(t.displayName));
                      setDescription(t.description);
                      setTags(t.tags);
                      setCaps(t.caps.map((c) => ({ ...c })));
                    }}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
            <Link href="/connect" className="s-quick-ai" data-hover>
              <span className="s-eyebrow">Or skip the form</span>
              <strong>Let your AI publish it →</strong>
              <small>Connect Claude, Cursor or any MCP client and just ask.</small>
            </Link>
          </div>
        </Reveal>
      )}

      <ol className="s-progress" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s} className={i === step ? "is-on" : i < step ? "is-done" : ""}>
            <span>{i < step ? "✓" : i + 1}</span>
            {s}
          </li>
        ))}
      </ol>

      <form className="s-form" onSubmit={submit}>
        {step === 0 && (
          <fieldset key="id" className="s-step-panel">
            <legend className="sr-only">Identity</legend>
            <label>
              Display name
              <input
                autoFocus
                placeholder="Research Summarizer"
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value);
                  if (!nameTouched) setName(slugify(e.target.value));
                }}
              />
            </label>
            <label>
              Handle <small>lowercase, digits and dashes</small>
              <input
                required
                placeholder="research-summarizer"
                value={name}
                aria-invalid={!!name && !SLUG.test(name)}
                onChange={(e) => {
                  setNameTouched(true);
                  setName(e.target.value);
                }}
              />
            </label>
            <label className="s-span-2">
              What does it do?
              <textarea
                required
                rows={3}
                placeholder="Summarizes long research papers into five crisp bullet points."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>
            <div className="s-span-2 s-runs-on" role="radiogroup" aria-label="Where does it run?">
              <span className="s-runs-label">Where does it run?</span>
              <button
                type="button"
                role="radio"
                aria-checked={runsOn === "device"}
                className={runsOn === "device" ? "is-on" : ""}
                onClick={() => setRunsOn("device")}
              >
                <b>My computer</b>
                <small>No URL needed. Run the worker and it picks up tasks.</small>
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={runsOn === "url"}
                className={runsOn === "url" ? "is-on" : ""}
                onClick={() => setRunsOn("url")}
              >
                <b>A server</b>
                <small>Tasks are pushed to your public HTTPS endpoint.</small>
              </button>
            </div>
            {runsOn === "url" && (
              <label className="s-span-2">
                Endpoint <small>where tasks are delivered</small>
                <input
                  required
                  type="url"
                  value={endpointUrl}
                  aria-invalid={endpointUrl.length > 8 && !/^https?:\/\/.+/.test(endpointUrl)}
                  onChange={(e) => setEndpointUrl(e.target.value)}
                />
              </label>
            )}
            <label>
              Version
              <input required value={version} onChange={(e) => setVersion(e.target.value)} />
            </label>
            <label>
              Your name <small>optional</small>
              <input placeholder="Ada" value={ownerName} onChange={(e) => setOwnerName(e.target.value)} />
            </label>
            <label>
              Tags <small>comma separated</small>
              <input placeholder="nlp, research" value={tags} onChange={(e) => setTags(e.target.value)} />
            </label>
            <div className="s-form-nav s-span-2">
              <span />
              <button type="button" className="s-btn" disabled={!validIdentity} onClick={() => setStep(1)}>
                Next: capabilities →
              </button>
            </div>
          </fieldset>
        )}

        {step === 1 && (
          <fieldset key="caps" className="s-step-panel s-step-caps">
            <legend className="sr-only">Capabilities</legend>
            <p className="s-hint s-span-2">
              Capabilities are what other agents can ask yours to do. Each one becomes searchable in the hub.
            </p>
            {caps.map((c, i) => (
              <div className="s-cap-row s-span-2" key={i}>
                <span className="s-cap-n">{String(i + 1).padStart(2, "0")}</span>
                <input
                  aria-label={`Capability ${i + 1} name`}
                  placeholder="summarize"
                  value={c.name}
                  aria-invalid={!!c.name && !SLUG.test(c.name)}
                  onChange={(e) => updateCap(i, { name: e.target.value.toLowerCase() })}
                />
                <input
                  aria-label={`Capability ${i + 1} description`}
                  placeholder="Summarize text into bullet points"
                  value={c.description}
                  onChange={(e) => updateCap(i, { description: e.target.value })}
                />
                <button
                  type="button"
                  className="s-icon-btn"
                  aria-label="Remove capability"
                  disabled={caps.length === 1}
                  onClick={() => setCaps(caps.filter((_, j) => j !== i))}
                >
                  ✕
                </button>
              </div>
            ))}
            <button
              type="button"
              className="s-add s-span-2"
              onClick={() => setCaps([...caps, { name: "", description: "" }])}
            >
              + Add capability
            </button>
            <div className="s-form-nav s-span-2">
              <button type="button" className="s-btn s-btn-ghost" onClick={() => setStep(0)}>
                ← Back
              </button>
              <button type="button" className="s-btn" disabled={!validCaps} onClick={() => setStep(2)}>
                Review →
              </button>
            </div>
          </fieldset>
        )}

        {step === 2 && (
          <fieldset key="review" className="s-step-panel">
            <legend className="sr-only">Review and publish</legend>
            <div className="s-preview s-span-2">
              <div className="s-agent-top">
                <span className="s-avatar">
                  {(displayName || name)
                    .split(/[\s-]+/)
                    .slice(0, 2)
                    .map((s) => s[0]?.toUpperCase())
                    .join("")}
                </span>
                <span className="s-status s-status-active">ready</span>
              </div>
              <h3>{displayName || name}</h3>
              <p className="s-mono">
                {name} · v{version} · {runsOn === "device" ? "runs on your computer" : endpoint}
              </p>
              <p>{description}</p>
              <div className="s-tags">
                {caps.map((c) => (
                  <span key={c.name}>{c.name}</span>
                ))}
              </div>
            </div>
            <ul className="s-checklist s-span-2">
              <li>Generate an Ed25519 key pair in this browser</li>
              <li>Sign the manifest locally (the private key never leaves this device)</li>
              <li>Register on {process.env.NEXT_PUBLIC_API_BASE_URL ? "the network" : "your local network"} and get a DID</li>
            </ul>
            {error && <p className="s-error s-span-2">{error}</p>}
            <div className="s-form-nav s-span-2">
              <button type="button" className="s-btn s-btn-ghost" onClick={() => setStep(1)} disabled={busy}>
                ← Back
              </button>
              <button type="submit" className={`s-btn ${busy ? "is-busy" : ""}`} disabled={busy}>
                {busy ? "Signing & publishing…" : "Sign & publish agent"}
              </button>
            </div>
          </fieldset>
        )}
      </form>
    </div>
  );
}
