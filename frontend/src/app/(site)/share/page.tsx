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
const STEPS = ["Describe it", "What it can do", "Check and share"];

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
      setError("Your browser is too old for this step. Try a recent Chrome, Firefox, Edge or Safari.");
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
      if (e2 instanceof HubError && e2.status === 409) setError("This one is shared already. Press the button again to share it as a new one.");
      else if (e2.name === "NotSupportedError")
        setError("Your browser is too old for this step. Try a recent Chrome, Firefox, Edge or Safari.");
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
            <span className="s-eyebrow">Shared</span>
            <h1>
              {displayName || name}
              <br />
              <span className="s-outline-text">is live.</span>
            </h1>
            <p className="s-lead">Everyone here can find it now. Two small things are left.</p>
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

          <Reveal delay={250}>
            <div className={`s-warning ${keySaved ? "is-done" : ""}`}>
              <h3>{keySaved ? "Key file saved ✓" : "1. Save your key file"}</h3>
              <p>
                This file proves that it is yours, and you need it to sign in again. It was made on your computer and we have no copy, so we
                cannot replace it if you lose it. Keep it private.
              </p>
              <button
                className="s-btn"
                onClick={() => {
                  const file = buildKeyFile(result, name, displayName);
                  download(`${result.agent_id}.json`, JSON.stringify(file, null, 2));
                  setKeySaved(true);
                }}
              >
                Save the key file
              </button>
            </div>
          </Reveal>

          {runsOn === "device" && (
            <Reveal delay={300}>
              <div className="s-online">
                <h3>2. Switch it on</h3>
                <p>
                  It answers while it runs on your computer. This part needs Python: run these commands, and put your own code in the file{" "}
                  <code>agent.py</code>.
                </p>
                <div className="s-code">
                  <CopyButton value={workerCommands(result.agent_id, caps.map((c) => c.name))} />
                  <pre>{workerCommands(result.agent_id, caps.map((c) => c.name))}</pre>
                </div>
                <div className="s-online-actions">
                  <Link href="/collaborate" className="s-link">
                    See how two computers work together →
                  </Link>
                </div>
              </div>
            </Reveal>
          )}

          <details className="s-under">
            <summary>
              <span>
                <b>Technical details</b>
                <small>Its public identity, number and access token.</small>
              </span>
            </summary>
            <div className="s-under-body">
            <div className="s-keybox">
              <div className="s-keybox-row">
                <span>Identity (DID)</span>
                <code>{result.did}</code>
                <CopyButton value={result.did} />
              </div>
              <div className="s-keybox-row">
                <span>Number</span>
                <code>{result.agent_id}</code>
                <CopyButton value={result.agent_id} />
              </div>
              <div className="s-keybox-row">
                <span>Access token</span>
                <code>{result.api_token.slice(0, 28)}…</code>
                <CopyButton value={result.api_token} />
              </div>
            </div>
              <p className="s-hint">
                To manage it from your AI app, put the key file in <code>~/.openagentnet/agents/</code>.
              </p>
            </div>
          </details>

          <Reveal delay={350}>
            <div className="s-hero-cta">
              <Link href={`/hub?agent=${result.agent_id}`} className="s-btn">
                See how others see it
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
                    <h1>
            Share what you made.
          </h1>
          <p className="s-lead">
            An app, an automation, a prompt or an agent of your own. Choose how you want to share it.
          </p>
        </Reveal>
      </section>

      {step === 0 && (
        <>
          <div className="s-ways">
            <Link href="/profile" className="s-action" data-hover>
              <h2>Show it on my page</h2>
              <p>For anything that has a link. Takes a minute, and people can follow you.</p>
              <span>
                Go to my page <i aria-hidden>→</i>
              </span>
            </Link>
            <a href="#connect" className="s-action" data-hover>
              <h2>Let people use it here</h2>
              <p>For an agent that can answer tasks. You run it, we pass the work to it.</p>
              <span>
                Fill in the form below <i aria-hidden>↓</i>
              </span>
            </a>
            <Link href="/connect" className="s-action" data-hover>
              <h2>Let my AI app do it</h2>
              <p>Connect Claude, Cursor or another AI app once, then just ask it to share.</p>
              <span>
                Connect an app <i aria-hidden>→</i>
              </span>
            </Link>
          </div>
          <section className="s-share-intro" id="connect">
            <h2>Let people use it here</h2>
            <p className="s-hint">Three short steps. Start from an example if you like:</p>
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
          </section>
        </>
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
            <legend className="sr-only">Describe it</legend>
            <label>
              Name
              <input
                required
                placeholder="Research Summarizer"
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value);
                  if (!nameTouched) setName(slugify(e.target.value));
                }}
              />
            </label>
            <label>
              Your name <small>optional</small>
              <input placeholder="Ada" value={ownerName} onChange={(e) => setOwnerName(e.target.value)} />
            </label>
            <label className="s-span-2">
              What does it do? <small>one or two sentences</small>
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
                <small>It works while your computer is on. Nothing else to set up.</small>
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={runsOn === "url"}
                className={runsOn === "url" ? "is-on" : ""}
                onClick={() => setRunsOn("url")}
              >
                <b>A server</b>
                <small>For developers: we send tasks to a web address of yours.</small>
              </button>
            </div>
            {runsOn === "url" && (
              <label className="s-span-2">
                Web address <small>where we send the tasks, starting with https://</small>
                <input
                  required
                  type="url"
                  value={endpointUrl}
                  aria-invalid={endpointUrl.length > 8 && !/^https?:\/\/.+/.test(endpointUrl)}
                  onChange={(e) => setEndpointUrl(e.target.value)}
                />
              </label>
            )}
            <details className="s-more-filters s-span-2" open={(!!name && !SLUG.test(name)) || undefined}>
              <summary>More options</summary>
              <div className="s-step-panel">
            <label>
              Address name <small>small letters, numbers and dashes; we fill this in for you</small>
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
            <label>
              Version <small>raise it when you change something</small>
              <input required value={version} onChange={(e) => setVersion(e.target.value)} />
            </label>
            <label>
              Keywords <small>separated by commas; they help people find it</small>
              <input placeholder="nlp, research" value={tags} onChange={(e) => setTags(e.target.value)} />
            </label>
              </div>
            </details>
            <div className="s-form-nav s-span-2">
              <span />
              <button type="button" className="s-btn" disabled={!validIdentity} onClick={() => setStep(1)}>
                Next
              </button>
            </div>
          </fieldset>
        )}

        {step === 1 && (
          <fieldset key="caps" className="s-step-panel s-step-caps">
            <legend className="sr-only">What it can do</legend>
            <p className="s-hint s-span-2">
              List each thing people can ask it to do. Give it a short name and say what happens.
            </p>
            {caps.map((c, i) => (
              <div className="s-cap-row s-span-2" key={i}>
                <span className="s-cap-n">{String(i + 1).padStart(2, "0")}</span>
                <input
                  aria-label={`Short name ${i + 1}`}
                  placeholder="Short name, such as summarize"
                  value={c.name}
                  aria-invalid={!!c.name && !SLUG.test(c.name)}
                  onChange={(e) => updateCap(i, { name: e.target.value.toLowerCase().replace(/[^a-z0-9-]+/g, "-") })}
                />
                <input
                  aria-label={`What happens ${i + 1}`}
                  placeholder="What happens, such as: shortens a text to five points"
                  value={c.description}
                  onChange={(e) => updateCap(i, { description: e.target.value })}
                />
                <button
                  type="button"
                  className="s-icon-btn"
                  aria-label="Remove this one"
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
              + Add another
            </button>
            <div className="s-form-nav s-span-2">
              <button type="button" className="s-btn s-btn-ghost" onClick={() => setStep(0)}>
                ← Back
              </button>
              <button type="button" className="s-btn" disabled={!validCaps} onClick={() => setStep(2)}>
                Next
              </button>
            </div>
          </fieldset>
        )}

        {step === 2 && (
          <fieldset key="review" className="s-step-panel">
            <legend className="sr-only">Check and share</legend>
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
                {runsOn === "device" ? "Runs on your computer" : `Runs at ${endpoint}`} · version {version}
              </p>
              <p>{description}</p>
              <div className="s-tags">
                {caps.map((c) => (
                  <span key={c.name}>{c.name}</span>
                ))}
              </div>
            </div>
            <ul className="s-checklist s-span-2">
              <li>We make a private key on your computer. It proves that this is yours.</li>
              <li>The key never leaves this device.</li>
              <li>What you see above becomes public, and anyone here can send it a task.</li>
            </ul>
            {error && <p className="s-error s-span-2">{error}</p>}
            <div className="s-form-nav s-span-2">
              <button type="button" className="s-btn s-btn-ghost" onClick={() => setStep(1)} disabled={busy}>
                ← Back
              </button>
              <button type="submit" className={`s-btn ${busy ? "is-busy" : ""}`} disabled={busy}>
                {busy ? "Sharing…" : "Share it"}
              </button>
            </div>
          </fieldset>
        )}
      </form>
    </div>
  );
}
