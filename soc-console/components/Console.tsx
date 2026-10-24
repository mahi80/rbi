"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { Chain, Approval, Proposal, RecommendedAction } from "../lib/types";
import { VERDICT_RANK } from "../lib/graph";
import BlastGraph from "./BlastGraph";
import IncidentList from "./IncidentList";
import HitlPanel from "./HitlPanel";
import ModelLoopStrip from "./ModelLoopStrip";
import AskAgentQ from "./AskAgentQ";

export default function Console({
  chains,
  approvals,
  proposals,
  fixtureMode,
  session,
  canDecide,
}: {
  chains: Chain[];
  approvals: Approval[];
  proposals: Proposal[];
  fixtureMode: boolean;
  session: { user: string; role: string };
  canDecide: boolean;
}) {
  const router = useRouter();
  // In live mode (pointed at a real backend) re-pull server data on a timer so incidents from a
  // running attack appear without a manual refresh. router.refresh() is a soft refresh, so the
  // selected incident and local UI state are preserved. Fixtures are static, so skip the poll.
  useEffect(() => {
    if (fixtureMode) return;
    const id = setInterval(() => router.refresh(), 4000);
    return () => clearInterval(id);
  }, [router, fixtureMode]);

  async function logout() {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } catch {
      /* fall through to the redirect regardless */
    }
    window.location.href = "/login";
  }

  const sorted = useMemo(
    () =>
      [...chains].sort((a, b) => {
        const r = (VERDICT_RANK[b.verdict] ?? 0) - (VERDICT_RANK[a.verdict] ?? 0);
        return r !== 0 ? r : b.started_at.localeCompare(a.started_at);
      }),
    [chains],
  );
  const [selId, setSelId] = useState<string>(sorted[0]?.chain_id ?? "");
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const selected = sorted.find((c) => c.chain_id === selId) ?? sorted[0];

  const counts = useMemo(() => {
    const c = { malicious: 0, suspicious: 0 };
    for (const ch of chains) {
      if (ch.verdict === "malicious") c.malicious++;
      else if (ch.verdict === "suspicious") c.suspicious++;
    }
    return c;
  }, [chains]);

  const onSelectAction = (a: RecommendedAction) => setFocusKey(`${a.action_type}:${a.target}`);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo">
            <b>AEGIS</b> SOC
          </span>
          <span className="tag">autonomous defense · human-in-the-loop</span>
        </div>
        <div className="live">
          <span className="pulse-dot" aria-hidden /> {fixtureMode ? "sample stream" : "live"}
        </div>
        <div className="counts">
          <span className="chip">
            <span className="dot" style={{ background: "var(--v-malicious)" }} /> malicious <span className="n">{counts.malicious}</span>
          </span>
          <span className="chip">
            <span className="dot" style={{ background: "var(--v-suspicious)" }} /> suspicious <span className="n">{counts.suspicious}</span>
          </span>
        </div>
        <div className="whoami">
          <span className="u">
            <b>{session.user}</b>
          </span>
          <span className="role">{session.role}</span>
          <button className="logout" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>

      <div className="cols">
        <IncidentList
          chains={sorted}
          selectedId={selected?.chain_id}
          onSelect={(id) => {
            setSelId(id);
            setFocusKey(null);
          }}
        />

        <section className="stage" aria-label="Blast-radius map">
          <div className="stage-grid" aria-hidden />
          {selected && (
            <>
              <div className="stage-head">
                <h1>
                  {selected.source} · <span className={`v-${selected.verdict}`}>{selected.verdict}</span>
                  {selected.triage === "swarm" && (
                    <span className="triage-badge" title="Investigated by the real AEGIS swarm (aegis.service)">
                      ⚡ live swarm
                    </span>
                  )}
                </h1>
                <p className="note">{selected.note}</p>
              </div>
              <BlastGraph chain={selected} onSelectAction={onSelectAction} />
              <div className="legend">
                <span><i style={{ background: "var(--swarm)" }} /> swarm worker</span>
                <span><i style={{ background: "var(--v-malicious)" }} /> reached / malicious</span>
                <span><i className="ring" /> crown-jewel asset</span>
                <span><i className="cut" /> isolate plan (min-cut)</span>
              </div>
            </>
          )}
        </section>

        {selected && (
          <HitlPanel chain={selected} approvals={approvals} focusKey={focusKey} fixtureMode={fixtureMode} canDecide={canDecide} />
        )}
      </div>

      <ModelLoopStrip proposals={proposals} fixtureMode={fixtureMode} canDecide={canDecide} />

      <AskAgentQ chain={selected} fixtureMode={fixtureMode} />
    </div>
  );
}
