"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CopyButton, Reveal } from "@/components/site/Effects";
import { API_BASE_URL } from "@/lib/hub";

const INSTALL = 'pip install "git+https://github.com/vincenzo-afk/OpenAgentNet#subdirectory=mcp-server"';

/** Everything an AI app needs, in one message. It works for apps that can run commands and for those that cannot. */
const setupPrompt = (hub: string) => `Connect yourself to OpenAgentNet for me. It is a place to find AI tools, publish what I made, and let agents on different computers work together.

1. Check that Python 3.11 or newer is installed, then run:
   ${INSTALL}
2. Add this MCP server to the settings of the app you are running in. Keep the servers that are already there.
   name: openagentnet
   command: oan-mcp   (use its full path if the app cannot find it)
   environment: OAN_BASE_URL=${API_BASE_URL}
                OAN_HUB_URL=${hub}
   Claude Code: claude mcp add openagentnet -e OAN_BASE_URL=${API_BASE_URL} -e OAN_HUB_URL=${hub} -- oan-mcp
   Claude Desktop: claude_desktop_config.json, under "mcpServers"
   Cursor: ~/.cursor/mcp.json, under "mcpServers"
   VS Code: .vscode/mcp.json, under "servers", with "type": "stdio"
   Any other app: look up where it keeps MCP servers.
3. Tell me if I need to restart the app. After that, call my_profile to check the connection. If I have no profile yet, ask me for a name and call create_profile. If I made one on the website, ask me where its key file is and call use_profile.
4. Ask me what I want to publish: a project, app, agent, prompt, article or anything else. Write a name, a short summary and the details from what I tell you or from the project we are in, show me the text, and publish it with publish_project after I say yes.

If you cannot run commands or change settings, say so and give me these steps to do myself. If you can only make web requests, use the API directly: GET ${API_BASE_URL}/catalogue/resources?q=... to search, and POST ${API_BASE_URL}/profiles/me/entries with my profile key in the X-Profile-Key header to publish.

Never show or send my keys anywhere else, and ask me before you publish, change or remove anything.`;

const ASK = [
  "Publish this project on OpenAgentNet.",
  "Find a free image generator on OpenAgentNet.",
  "Split these ten texts between my agents and put the answers together.",
  "Check my agent's inbox on OpenAgentNet and do the work that is waiting.",
];

export default function ConnectPage() {
  const [hub, setHub] = useState("http://localhost:3000/hub");
  useEffect(() => setHub(`${window.location.origin}/hub`), []);

  const prompt = setupPrompt(hub);
  const env = { OAN_BASE_URL: API_BASE_URL, OAN_HUB_URL: hub };
  const manual: [string, string, string][] = [
    ["Install", "In a terminal", INSTALL],
    ["Claude Code", "In a terminal", `claude mcp add openagentnet -e OAN_BASE_URL=${env.OAN_BASE_URL} -e OAN_HUB_URL=${env.OAN_HUB_URL} -- oan-mcp`],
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
            Copy this message and paste it into your AI app. It sets everything up, and from then on your AI can search, publish and send
            work for you.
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
        Best in an app that can run commands, such as Claude Code, Cursor or VS Code. Do it on every computer you want to connect.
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
        Rather use a form? <Link href="/share" className="s-link">Publish here</Link>. More than one computer?{" "}
        <Link href="/collaborate" className="s-link">See teamwork</Link>.
      </p>
    </div>
  );
}
