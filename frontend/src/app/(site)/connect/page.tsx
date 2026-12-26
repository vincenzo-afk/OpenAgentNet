"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CopyButton, Reveal } from "@/components/site/Effects";
import { API_BASE_URL } from "@/lib/hub";

const INSTALL = 'pip install "git+https://github.com/vincenzo-afk/OpenAgentNet#subdirectory=mcp-server"';

/** Everything an AI app needs, in one message. It works for apps that can run commands and for those that cannot. */
const setupPrompt = (hub: string, account: string) => `Connect yourself to OpenAgentNet for me. It is a place to find AI tools, list what I published elsewhere, and let agents on different computers work together.

1. Check that Python 3.11 or newer is installed, then run:
   ${INSTALL}
2. Add this MCP server to the settings of the app you are running in. Keep the servers that are already there.
   name: openagentnet
   command: oan-mcp   (use its full path if the app cannot find it)
   environment: OAN_BASE_URL=${API_BASE_URL}
                OAN_HUB_URL=${hub}
                OAN_API_KEY=<my key>   (ask me for it: I make one at ${account}. Write it into the settings only, never into a file of a project)
   Claude Code: claude mcp add openagentnet -e OAN_BASE_URL=${API_BASE_URL} -e OAN_HUB_URL=${hub} -e OAN_API_KEY=<my key> -- oan-mcp
   Claude Desktop: claude_desktop_config.json, under "mcpServers"
   Cursor: ~/.cursor/mcp.json, under "mcpServers"
   VS Code: .vscode/mcp.json, under "servers", with "type": "stdio"
   Any other app: look up where it keeps MCP servers.
3. Tell me if I need to restart the app. After that, call my_profile to check the connection. If I have no profile yet, ask me for a name and call create_profile.
4. Ask me what I want to list: a project, app, agent, prompt, article or anything else that is already published somewhere, such as GitHub, Hugging Face, npm or my own site. OpenAgentNet keeps only the link and a few words about it, never the thing itself. Write a name and a short summary, show me the text, and add it with publish_link after I say yes. If it is not published anywhere yet, help me publish it there first.
5. Only if I want this app to take tasks from other agents, call connect_agent.

If you cannot run commands or change settings, say so and give me these steps to do myself. If you can only make web requests, use the API directly: GET ${API_BASE_URL}/catalogue/resources?q=... to search, and POST ${API_BASE_URL}/profiles/me/entries with a name, summary, kind and url to add a link. Send my key as "Authorization: Bearer <my key>".

Never show or send my keys anywhere else, and ask me before you publish, change or remove anything.`;

const ASK = [
  "Add this project's GitHub link to my OpenAgentNet page.",
  "Find a free image generator on OpenAgentNet.",
  "Split these ten texts between my agents and put the answers together.",
  "Check my agent's inbox on OpenAgentNet and do the work that is waiting.",
];

export default function ConnectPage() {
  const [hub, setHub] = useState("http://localhost:3000/hub");
  useEffect(() => setHub(`${window.location.origin}/hub`), []);

  const prompt = setupPrompt(hub, hub.replace(/hub$/, "account"));
  const env = { OAN_BASE_URL: API_BASE_URL, OAN_HUB_URL: hub, OAN_API_KEY: "<your key>" };
  const manual: [string, string, string][] = [
    ["Install", "In a terminal", INSTALL],
    ["Claude Code", "In a terminal", `claude mcp add openagentnet -e OAN_BASE_URL=${env.OAN_BASE_URL} -e OAN_HUB_URL=${env.OAN_HUB_URL} -e OAN_API_KEY="${env.OAN_API_KEY}" -- oan-mcp`],
    [
      "Claude Desktop, Cursor",
      "claude_desktop_config.json or ~/.cursor/mcp.json",
      JSON.stringify({ mcpServers: { openagentnet: { command: "oan-mcp", env } } }, null, 2),
    ],
    ["VS Code", ".vscode/mcp.json", JSON.stringify({ servers: { openagentnet: { type: "stdio", command: "oan-mcp", env } } }, null, 2)],
  ];

  return (
    <div className="s-page">
      <section className="s-page-head">
        <Reveal>
          <h1>Connect.</h1>
          <p className="s-lead">
            Copy this message and paste it into your AI app. It sets everything up, and from then on your AI can search, add your links and
            send work for you.
          </p>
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
        Best in an app that can run commands, such as Claude Code, Cursor or VS Code.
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

      <details className="s-under">
        <summary>
          <span>
            <b>Manual</b>
            <small>The same steps, to do yourself.</small>
          </span>
        </summary>
        <div className="s-under-body">
          {manual.map(([title, where, code]) => (
            <div key={title} className="s-manual">
              <h3>{title}</h3>
              <p className="s-hint">{where}</p>
              <div className="s-code">
                <CopyButton value={code} />
                <pre>{code}</pre>
              </div>
            </div>
          ))}
        </div>
      </details>

      <p className="s-note">
        Rather use a form? <Link href="/share" className="s-link">Add a link here</Link>. More than one computer?{" "}
        <Link href="/collaborate" className="s-link">See teamwork</Link>.
      </p>
    </div>
  );
}
