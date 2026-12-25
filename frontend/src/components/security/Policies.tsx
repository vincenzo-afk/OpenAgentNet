"use client";

import { FormEvent, useState } from "react";
import { ask } from "@/lib/ask";
import { day } from "@/lib/intel";
import { changes, choices, flat, ruleName, STATE, VALUE, type OpenPolicy, type Overview, type Rules, type Space } from "@/lib/security";
import { Loaded, short, Sure, useAct, useAsk } from "./parts";

const GROUPS: Record<string, string> = { agents: "Agents", memory: "Memory", tools: "Tools", delegation: "Lending", data_transfer: "Data", content: "Texts", watch: "Watch" };
const said = (v: string | number | boolean) => VALUE[String(v)] ?? String(v);

/** Everyone may read these, signed in or not. */
export function Policies() {
  const from = useAsk<OpenPolicy>("/security/policy", null);
  return (
    <Loaded from={from}>
      {(p) => (
        <>
          <p className="s-muted">Version {p.version}</p>
          {Object.entries(p.policy).map(([group, rules]) => (
            <section key={group} className="s-res-section">
              <h2>{GROUPS[group] ?? group}</h2>
              <ul className="s-safe-rows">
                {flat(rules as Rules, `${group}.`).map(([path, v]) => <li key={path}><span>{ruleName(path)}</span><b>{said(v)}</b></li>)}
              </ul>
            </section>
          ))}
          <section className="s-res-section">
            <h2>Roles</h2>
            <ul className="s-safe-rows">
              {Object.entries(p.roles).map(([role, may]) => <li key={role}><span>{role}</span><span className="s-muted">{may.map((m) => MAY[m] ?? m).join(", ")}</span></li>)}
            </ul>
          </section>
        </>
      )}
    </Loaded>
  );
}
const MAY: Record<string, string> = { see: "look", join: "add own agents", decide: "answer questions", audit: "read the record", manage: "manage people and rules", delete: "delete it" };

function RuleForm({ w, platform, reload }: { w: Space; platform: Rules; reload: () => void }) {
  const { act, busy, note } = useAct(reload);
  const limits = Object.fromEntries(flat(platform)), now = flat(w.effective);
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const values = Object.fromEntries(
      now.map(([path, v]) => {
        const got = f.get(path);
        return [path, got === null ? v : typeof v === "boolean" ? got === "true" : typeof v === "number" ? Number(got) : String(got)];
      }),
    );
    void act(() => ask("profile", `/security/workspaces/${w.id}/policy`, "PUT", { policy: changes(values, platform), version: w.policy_version }), "Saved. It counts from now on.");
  }
  return (
    <form className="s-form" onSubmit={save} key={w.policy_version}>
      <ul className="s-safe-rows">
        {now.map(([path, v]) => {
          const limit = limits[path];
          const ways = typeof limit === "number" || limit === undefined ? [] : choices(path, limit);
          return (
            <li key={path}>
              <label htmlFor={`${w.id}-${path}`}>{ruleName(path)}</label>
              {typeof v === "number" ? (
                <input id={`${w.id}-${path}`} name={path} type="number" required min={path === "delegation.maximum_depth" ? 0 : 1} max={Number(limit)} defaultValue={v} />
              ) : ways.length < 2 ? (
                <b title="Set by the platform">{said(v)}</b>
              ) : (
                <select id={`${w.id}-${path}`} name={path} defaultValue={String(v)}>{ways.map((c) => <option key={String(c)} value={String(c)}>{said(c)}</option>)}</select>
              )}
            </li>
          );
        })}
      </ul>
      {note}
      <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>Save rules</button></div>
    </form>
  );
}

function History({ id }: { id: string }) {
  const from = useAsk<{ items: { version: number; policy: Rules | null; changed_by: string; created_at: string }[] }>(`/security/workspaces/${id}/policy/versions`);
  return (
    <Loaded from={from}>
      {({ items }) =>
        items.length === 0 ? <p className="s-muted">The rules were never changed.</p> : (
          <ul className="s-safe-rows">
            {items.map((v) => (
              <li key={v.version}>
                <span>
                  Version {v.version} by {v.changed_by}
                  <small className="s-muted"> · {flat(v.policy ?? {}).map(([k, x]) => `${ruleName(k)}: ${said(x)}`).join("; ") || "same as the platform"}</small>
                </span>
                <span className="s-muted">{day(v.created_at)}</span>
              </li>
            ))}
          </ul>
        )
      }
    </Loaded>
  );
}

function One({ id, gone }: { id: string; gone: () => void }) {
  const from = useAsk<Space>(`/security/workspaces/${id}`);
  const platform = useAsk<OpenPolicy>("/security/policy", null);
  const { act, busy, note } = useAct(from.reload);
  const at = `/security/workspaces/${id}`;
  return (
    <Loaded from={from}>
      {(w) => {
        const manage = w.may.includes("manage");
        return (
          <div className="s-safe-more">
            {note}
            <h4>People</h4>
            <ul className="s-safe-rows">
              {w.members.map((m) => (
                <li key={m.handle}>
                  <span>{m.name} <span className="s-muted">@{m.handle} · {m.role}</span></span>
                  {manage && m.role !== "owner" && <Sure label="Remove" ask="Their agents leave this workspace too." busy={busy} onYes={() => void act(() => ask("profile", `${at}/members/${m.handle}`, "DELETE"), "Removed.")} />}
                </li>
              ))}
            </ul>
            {manage && (
              <form
                className="s-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget, f = new FormData(form), who = String(f.get("handle")).trim().replace(/^@/, "").toLowerCase();
                  void act(async () => {
                    await ask("profile", `${at}/members/${encodeURIComponent(who)}`, "PUT", { role: f.get("role") });
                    form.reset();
                  }, "Saved.");
                }}
              >
                <div className="s-pform-row">
                  <label>Profile address <input name="handle" required maxLength={31} autoCapitalize="none" spellCheck={false} /></label>
                  <label>
                    Role
                    <select name="role" defaultValue="collaborator">
                      <option value="observer">Observer: looks</option>
                      <option value="collaborator">Collaborator: adds own agents</option>
                      <option value="operator">Operator: answers questions, reads the record</option>
                      <option value="admin">Admin: manages people and rules</option>
                    </select>
                  </label>
                </div>
                <div className="s-toolbar"><button className="s-btn s-btn-sm s-btn-ghost" disabled={busy}>Add or change</button></div>
              </form>
            )}
            <h4>Agents</h4>
            {w.agents.length === 0 && <p className="s-muted">None. Put one in from its settings on the Agents page.</p>}
            <ul className="s-safe-rows">
              {w.agents.map((a) => (
                <li key={a.agent_id}>
                  <span>{a.name} <span className="s-muted">{short(a.agent_id)} · @{a.owner} · {STATE[a.state]}</span></span>
                  {manage && <Sure label="Take out" ask="It can no longer use what this workspace shares." busy={busy} onYes={() => void act(() => ask("profile", `${at}/agents/${a.agent_id}`, "DELETE"), "Taken out.")} />}
                </li>
              ))}
            </ul>
            {manage && platform.data && (
              <details>
                <summary>Rules</summary>
                <RuleForm w={w} platform={platform.data.policy} reload={from.reload} />
              </details>
            )}
            {w.may.includes("audit") && (
              <details>
                <summary>Earlier rules</summary>
                <History key={w.policy_version} id={id} />
              </details>
            )}
            <div className="s-mod-actions">
              {manage && (
                <Sure
                  label={w.isolated ? "End isolation" : "Isolate"}
                  ask={w.isolated ? "Agents outside can be reached again, as the rules allow." : "Nothing goes in or out: no messages, tasks or memory to or from agents outside, until you end it."}
                  busy={busy}
                  onYes={() => void act(() => ask("profile", `${at}/isolation`, "PUT", { isolated: !w.isolated }), w.isolated ? "Open again." : "Isolated.")}
                />
              )}
              {w.may.includes("delete") && <Sure label="Delete" ask="The workspace and its rules are deleted. Agents stay with their owners. This cannot be undone." busy={busy} onYes={() => void act(async () => { await ask("profile", at, "DELETE"); gone(); }, "Deleted.")} />}
            </div>
          </div>
        );
      }}
    </Loaded>
  );
}

export function Spaces() {
  const from = useAsk<{ items: Overview["workspaces"] }>("/security/workspaces");
  const [open, setOpen] = useState<string | null>(null);
  const { act, busy, note } = useAct(from.reload);
  return (
    <Loaded from={from}>
      {({ items }) => (
        <>
          {note}
          {items.length === 0 && <p className="s-empty">No workspaces yet. Make one below, then put your agents into it.</p>}
          <ul className="s-mod-list">
            {items.map((w) => (
              <li key={w.id} className="s-mod-item">
                <div className="s-mod-meta"><span className="s-tag">{w.role}</span>{w.isolated && <span className="s-tag">Isolated</span>}</div>
                <h3>{w.name}</h3>
                <div className="s-mod-actions"><button type="button" className="s-btn s-btn-sm" aria-expanded={open === w.id} onClick={() => setOpen(open === w.id ? null : w.id)}>{open === w.id ? "Close" : "Manage"}</button></div>
                {open === w.id && <One id={w.id} gone={from.reload} />}
              </li>
            ))}
          </ul>
          <section className="s-res-section">
            <h2>New</h2>
            <form
              className="s-form s-pform"
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget, name = String(new FormData(form).get("name")).trim();
                void act(async () => {
                  await ask("profile", "/security/workspaces", "POST", { name });
                  form.reset();
                }, "Made.");
              }}
            >
              <label>Name <input name="name" required minLength={2} maxLength={60} /></label>
              <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>Make workspace</button></div>
            </form>
          </section>
        </>
      )}
    </Loaded>
  );
}
