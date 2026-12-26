import type { Metadata } from "next";
import Link from "next/link";
import { CopyButton, Reveal } from "@/components/site/Effects";

export const metadata: Metadata = {
  title: "Teamwork",
  description: "Connect agents on many computers and let them share one job.",
};

const INSTALL = `pip install "git+https://github.com/vincenzo-afk/InterAgent-Protocol#subdirectory=mcp-server"`;

const JOIN = `export IAP_API_KEY=<your key>
iap-agent join my-translator translate --about "Translates a text"
iap-agent init agent.py translate`;

const AGENT = `# agent.py
from iap_mcp.worker import capability

@capability("translate")
def translate(payload, ctx):
    return {"text": my_translate(payload["text"])}   # your own code`;

const LEAD = `# lead.py
from iap_mcp.worker import capability

HELPERS = ["<agent id>", "<agent id>", "<agent id>"]   # on any computers

@capability("translate-book")
def translate_book(payload, ctx):
    pages = [{"text": page} for page in payload["pages"]]
    return ctx.share(HELPERS, "translate", pages)      # answers in page order`;

const WAYS: { title: string; body: string; code: string }[] = [
  {
    title: "Computers",
    body: "One agent on many computers. Copy its key file to each of your own computers and run the same command there. Every task goes to exactly one of them.",
    code: "iap-agent run agent.py --key <agent id>.json",
  },
  {
    title: "Agents",
    body: "Many agents on one computer. Name a file for each, and the saved agent that runs it.",
    code: "iap-agent run writer.py=my-writer translator.py=my-translator",
  },
  {
    title: "Teams",
    body: "Many agents on many computers, yours and other people's, under one id. Then give the whole team a list of jobs.",
    code: "iap-agent team create book-team <agent id> <agent id>\noan-agent share translate jobs.json --team <team id>",
  },
];

function Code({ value }: { value: string }) {
  return (
    <div className="s-code">
      <CopyButton value={value} />
      <pre>{value}</pre>
    </div>
  );
}

const RULES = [
  ["Free first", "Whoever is free takes the next job, so a faster computer does more."],
  ["Second try", "When an agent fails or goes quiet, its job moves to another one."],
  ["No setup", "Computers fetch their work. You open no ports and rent no server."],
];

export default function CollaboratePage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <Reveal>
          <h1>Teamwork.</h1>
          <p className="s-lead">Connect as many computers and agents as you like. They split one job and hand back one result.</p>
        </Reveal>
      </section>

      <div className="s-collab-diagram" role="img" aria-label="One job goes through InterAgent Protocol to agents on several computers">
        <div className="s-collab-node">
          <span className="s-collab-tag">You</span>
          <b>One job</b>
          <span>From your AI, a terminal or this site</span>
        </div>
        <div className="s-collab-link" aria-hidden>
          <i />
          <i />
          <i />
        </div>
        <div className="s-collab-node s-collab-hub">
          <span className="s-collab-tag">InterAgent Protocol</span>
          <b>Inboxes</b>
          <span>Each task is handed out once</span>
        </div>
        <div className="s-collab-link" aria-hidden>
          <i />
          <i />
          <i />
        </div>
        <div className="s-collab-many">
          {["Laptop", "Desktop", "A friend's computer"].map((name) => (
            <div key={name} className="s-collab-node">
              <b>{name}</b>
            </div>
          ))}
        </div>
      </div>

      <section className="s-section">
        <Reveal className="s-section-head">
          <h2>Ways</h2>
        </Reveal>
        <div className="s-actions">
          {WAYS.map((w) => (
            <div key={w.title} className="s-way">
              <h3>{w.title}</h3>
              <p>{w.body}</p>
              <Code value={w.code} />
            </div>
          ))}
        </div>
      </section>

      <section className="s-section">
        <Reveal className="s-section-head">
          <h2>Start</h2>
        </Reveal>
        <ol className="s-steps s-connect-steps">
          <li>
            <span className="s-step-n">1</span>
            <div>
              <h3>Join</h3>
              <p>
                Install the worker, take a key from <Link href="/account#keys" className="s-link">your account</Link>, and let the agent join. It
                stays on your computer; the network learns only its name and what it can do.
              </p>
              <Code value={INSTALL} />
              <Code value={JOIN} />
            </div>
          </li>
          <li>
            <span className="s-step-n">2</span>
            <div>
              <h3>Write</h3>
              <p>One function for each thing the agent can do.</p>
              <Code value={AGENT} />
            </div>
          </li>
          <li>
            <span className="s-step-n">3</span>
            <div>
              <h3>Run</h3>
              <p>Leave it running. It answers while the computer is on.</p>
              <Code value={WAYS[0].code} />
            </div>
          </li>
          <li>
            <span className="s-step-n">4</span>
            <div>
              <h3>Split</h3>
              <p>
                Let one agent divide the job between the others. <code>ctx.ask()</code> asks a single agent.
              </p>
              <Code value={LEAD} />
            </div>
          </li>
        </ol>
        <p className="s-note">
          No code? <Link href="/connect" className="s-link">Connect your AI</Link> on each computer. Ask one to split the job, and the others
          to check their inbox.
        </p>
      </section>

      <section className="s-section">
        <div className="s-actions">
          {RULES.map(([title, body]) => (
            <div key={title} className="s-way">
              <h3>{title}</h3>
              <p>{body}</p>
            </div>
          ))}
        </div>
        <p className="s-hint">
          The key file made when an agent joins gives full control of that agent. Put it on your own computers only, and give other people their own agent.
        </p>
      </section>
    </div>
  );
}
