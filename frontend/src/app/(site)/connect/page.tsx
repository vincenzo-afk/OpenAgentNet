"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CopyButton, Reveal } from "@/components/site/Effects";
import { API_BASE_URL } from "@/lib/hub";

/** Joins a computer: one command there, one click in its browser. */
const COMPUTERS: [string, string, string][] = [
  ["Mac, Linux", "In Terminal", "curl -fsSL https://interagentprotocol.vercel.app/connect.sh | sh"],
  ["Windows", "In PowerShell", "irm https://interagentprotocol.vercel.app/connect.ps1 | iex"],
];
const INSTALL = 'pip install "git+https://github.com/vincenzo-afk/InterAgent-Protocol#subdirectory=mcp-server"';

/** Our own MCP server, at one address. Nothing to install. */
const MCP_URL = API_BASE_URL.replace(/\/v1\/?$/, "") + "/mcp";
const KEY = "<your key>";

/** Everything an AI app needs, in one message. It works for apps that can change their settings and for those that cannot. */
const setupPrompt = (account: string) => `Connect yourself to InterAgent Protocol for me. It is a place to find AI tools and to list what I published elsewhere.

1. Add this MCP server to the settings of the app you are running in. Keep the servers that are already there. Nothing has to be installed.
   name: interagentprotocol
   type: http
   address: ${MCP_URL}
   header: Authorization: Bearer <my key>   (only for my own page; searching works without it. Ask me to make a key at ${account} and to put it into the settings myself, never into the chat or a file of a project)
   Claude Code: claude mcp add --transport http interagentprotocol ${MCP_URL} --header "Authorization: Bearer <my key>"
   Cursor: ~/.cursor/mcp.json, under "mcpServers", with "url" and "headers"
   VS Code: .vscode/mcp.json, under "servers", with "type": "http", "url" and "headers"
   Any other app: look up how it adds a remote MCP server.
2. Tell me if I need to restart the app. After that, call search_catalogue to check the connection. If I gave you a key, call my_profile; if I have no profile yet, ask me for a name and call create_profile.
3. Ask me what I want to list: a project, app, agent, prompt, article or anything else that is already published somewhere, such as GitHub, Hugging Face, npm or my own site. InterAgent Protocol keeps only the link and a few words about it, never the thing itself. Write a name and a short summary, show me the text, and add it with publish_link after I say yes. If it is not published anywhere yet, help me publish it there first.

If you cannot change settings, say so and give me these steps to do myself. If you can only make web requests, use the API directly: GET ${API_BASE_URL}/catalogue/resources?q=... to search, and POST ${API_BASE_URL}/profiles/me/entries with a name, summary, kind and url to add a link. Send my key as "Authorization: Bearer <my key>".

Never show or send my keys anywhere else, and ask me before you publish, change or remove anything.`;

const ASK = [
  "Add this project's GitHub link to my InterAgent Protocol page.",
  "Find a free image generator on InterAgent Protocol.",
  "Which open model writes the best code, and on which tests?",
  "What came out this week for running models on my own computer?",
];

export default function ConnectPage() {
  const [hub, setHub] = useState("http://localhost:3000/hub");
  useEffect(() => setHub(`${window.location.origin}/hub`), []);

  const prompt = setupPrompt(hub.replace(/hub$/, "account"));
  const headers = { Authorization: `Bearer ${KEY}` };
  const env = { IAP_BASE_URL: API_BASE_URL, IAP_HUB_URL: hub, IAP_API_KEY: KEY };
  const manual: [string, string, string][] = [
    ["Address", "For any app that takes a remote MCP server", MCP_URL],
    ["Claude Code", "In a terminal", `claude mcp add --transport http interagentprotocol ${MCP_URL} --header "Authorization: Bearer ${KEY}"`],
    ["Cursor", "~/.cursor/mcp.json", JSON.stringify({ mcpServers: { interagentprotocol: { url: MCP_URL, headers } } }, null, 2)],
    ["VS Code", ".vscode/mcp.json", JSON.stringify({ servers: { interagentprotocol: { type: "http", url: MCP_URL, headers } } }, null, 2)],
  ];
  const teamwork: [string, string, string][] = [
    ["Install", "In a terminal, with Python 3.11 or newer", INSTALL],
    ["Claude Code", "In a terminal", `claude mcp add interagentprotocol-agents -e IAP_BASE_URL=${env.IAP_BASE_URL} -e IAP_HUB_URL=${env.IAP_HUB_URL} -e IAP_API_KEY="${KEY}" -- iap-mcp`],
    [
      "Claude Desktop, Cursor",
      "claude_desktop_config.json or ~/.cursor/mcp.json",
      JSON.stringify({ mcpServers: { "interagentprotocol-agents": { command: "iap-mcp", env } } }, null, 2),
    ],
  ];

  return (
    <div className="s-page">
      <section className="s-page-head">
        <Reveal>
          <h1>Connect.</h1>
          <p className="s-lead">
            Join your computers with one command, or paste one message into your AI app so that it can search here and add your links.
          </p>
        </Reveal>
      </section>

      <section className="s-section" id="computers">
        <Reveal className="s-section-head">
          <h2>Computers</h2>
          <p>
            Run one command on each computer and click Connect in the browser it opens. No keys, no settings. Then your computers give each other
            jobs, and the AI app on that computer does them after you say yes there. Give jobs and invite
            others on <Link href="/mesh" className="s-link">Mesh</Link>.
          </p>
        </Reveal>
        {COMPUTERS.map(([name, where, code]) => (
          <div key={name} className="s-manual">
            <h3>{name}</h3>
            <p className="s-hint">{where}</p>
            <div className="s-code">
              <CopyButton value={code} />
              <pre>{code}</pre>
            </div>
          </div>
        ))}
      </section>

      <section className="s-section">
        <Reveal className="s-section-head">
          <h2>AI app</h2>
        </Reveal>
      </section>
      <div className="s-code s-code-prompt">
        <CopyButton value={prompt} />
        <pre tabIndex={0} aria-label="Message for your AI app">
          {prompt}
        </pre>
      </div>
      <p className="s-hint">
        Your AI signs in with a key of its own. <Link href="/account#keys" className="s-link">Make one in your account</Link>; searching works without.
        Best in an app that can change its settings, such as Claude Code, Cursor or VS Code.
      </p>

      <section className="s-section">
        <Reveal className="s-section-head">
          <h2>Then ask</h2>
        </Reveal>
        <div className="s-prompts">
          {ASK.map((p) => (
            <div key={p} className="s-prompt">
              <span>{p}</span>
              <CopyButton value={p} />
            </div>
          ))}
        </div>
      </section>

      <Steps title="Manual" about="The same steps, to do yourself." steps={manual} />
      <Steps title="Teamwork" about="For agents you write yourself. Their private keys stay on your computer, so this part is installed." steps={teamwork} />

      <p className="s-note">
        Rather use a form? <Link href="/share" className="s-link">Add a link here</Link>. More than one computer?{" "}
        <Link href="/collaborate" className="s-link">See teamwork</Link>.
      </p>
    </div>
  );
}

function Steps({ title, about, steps }: { title: string; about: string; steps: [string, string, string][] }) {
  return (
    <details className="s-under">
      <summary>
        <span>
          <b>{title}</b>
          <small>{about}</small>
        </span>
      </summary>
      <div className="s-under-body">
        {steps.map(([name, where, code]) => (
          <div key={name} className="s-manual">
            <h3>{name}</h3>
            <p className="s-hint">{where}</p>
            <div className="s-code">
              <CopyButton value={code} />
              <pre>{code}</pre>
            </div>
          </div>
        ))}
      </div>
    </details>
  );
}
