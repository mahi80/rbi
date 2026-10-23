"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as d3 from "d3";
import type { Chain, GraphNode, RecommendedAction } from "../lib/types";
import { chainToGraph } from "../lib/graph";

type SimNode = GraphNode & d3.SimulationNodeDatum;
type SimLink = d3.SimulationLinkDatum<SimNode> & { kind?: string; choke?: boolean };

const VCOLOR: Record<string, string> = {
  malicious: "var(--v-malicious)",
  suspicious: "var(--v-suspicious)",
  benign: "var(--v-benign)",
  uncertain: "var(--v-uncertain)",
};
const GLYPH: Record<string, string> = { alert: "!", host: "H", service: "S", identity: "ID", data: "DB", worker: "" };

function nodeColor(n: GraphNode): string {
  if (n.kind === "worker") return "var(--swarm)";
  return VCOLOR[n.verdict ?? "uncertain"] ?? "var(--v-uncertain)";
}
function nodeRadius(n: GraphNode): number {
  if (n.kind === "alert") return 19;
  if (n.kind === "worker") return n.id === "__aegis" ? 15 : 9;
  return (n.critical ? 17 : 13);
}

export default function BlastGraph({ chain, onSelectAction }: { chain: Chain; onSelectAction?: (a: RecommendedAction, nodeId: string) => void }) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; n: GraphNode } | null>(null);
  const graph = useMemo(() => chainToGraph(chain), [chain]);
  const reduceMotion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    const svgEl = svgRef.current;
    const wrap = wrapRef.current;
    if (!svgEl || !wrap) return;

    const nodes: SimNode[] = graph.nodes.map((n) => ({ ...n }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const links: SimLink[] = graph.edges
      .filter((e) => byId.has(e.source) && byId.has(e.target))
      .map((e) => ({ source: e.source, target: e.target, kind: e.kind, choke: e.choke }));

    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    const root = svg.append("g");
    const linkSel = root.append("g").attr("class", "links");
    const nodeSel = root.append("g").attr("class", "nodes");

    const reachedFlow = (l: SimLink) => (l.kind === "attack" || l.kind === "lateral" || l.kind === "exfil");
    const link = linkSel
      .selectAll("line")
      .data(links)
      .join("line")
      .attr("class", (l) => `link ${l.kind ?? ""} ${l.choke ? "choke" : ""} ${!l.choke && !reduceMotion && reachedFlow(l) ? "flow" : ""}`);

    const g = nodeSel
      .selectAll<SVGGElement, SimNode>("g.node")
      .data(nodes, (d) => d.id)
      .join("g")
      .attr("class", (d) => `node${d.reached ? " reached" : ""}${d.critical ? " crit" : ""}`)
      .attr("tabindex", 0)
      .style("color", (d) => nodeColor(d))
      .on("click", (_e, d) => {
        if (d.action && onSelectAction) onSelectAction(d.action, d.id);
      })
      .on("mousemove", (e, d) => {
        const r = wrap.getBoundingClientRect();
        setTip({ x: e.clientX - r.left + 12, y: e.clientY - r.top + 12, n: d });
      })
      .on("mouseleave", () => setTip(null));

    g.filter((d) => !!d.critical).append("circle").attr("class", "ring").attr("r", (d) => nodeRadius(d) + 5);
    g.append("circle").attr("r", (d) => nodeRadius(d)).attr("fill", (d) => nodeColor(d));
    g.append("text")
      .attr("class", "glyph")
      .attr("text-anchor", "middle")
      .attr("dy", "0.34em")
      .text((d) => GLYPH[d.kind] ?? "");
    // containment-action shield badge
    g.filter((d) => !!d.action)
      .append("circle")
      .attr("class", "shield")
      .attr("r", 5)
      .attr("cx", (d) => nodeRadius(d) - 2)
      .attr("cy", (d) => -nodeRadius(d) + 2);
    g.append("text")
      .attr("class", "lbl")
      .attr("text-anchor", "middle")
      .attr("dy", (d) => nodeRadius(d) + 14)
      .text((d) => (d.kind === "worker" && d.id === "__aegis" ? "AEGIS" : d.label));

    // one orchestrated motion: swarm workers scale in, staggered
    if (!reduceMotion) {
      g.filter((d) => d.kind === "worker" && d.id !== "__aegis")
        .attr("opacity", 0)
        .transition()
        .delay((_d, i) => 120 * i)
        .duration(420)
        .attr("opacity", 1);
    }

    const sim = d3
      .forceSimulation<SimNode>(nodes)
      .force(
        "link",
        d3
          .forceLink<SimNode, SimLink>(links)
          .id((d) => d.id)
          .distance((l) => (l.kind === "swarm" ? 58 : 108))
          .strength((l) => (l.kind === "swarm" ? 0.6 : 0.35)),
      )
      .force("charge", d3.forceManyBody().strength(-260))
      .force("collide", d3.forceCollide<SimNode>().radius((d) => nodeRadius(d) + 14))
      .force("x", d3.forceX<SimNode>().strength(0.05))
      .force("y", d3.forceY<SimNode>().strength(0.07));

    const fit = () => {
      const w = wrap.clientWidth || 800;
      const h = wrap.clientHeight || 600;
      svg.attr("viewBox", `0 0 ${w} ${h}`);
      sim.force("center", d3.forceCenter(w / 2, h / 2));
      const alert = byId.get("__alert");
      if (alert) {
        alert.fx = w * 0.16;
        alert.fy = h * 0.5;
      }
      sim.alpha(0.9).restart();
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(wrap);

    sim.on("tick", () => {
      link
        .attr("x1", (l) => (l.source as SimNode).x ?? 0)
        .attr("y1", (l) => (l.source as SimNode).y ?? 0)
        .attr("x2", (l) => (l.target as SimNode).x ?? 0)
        .attr("y2", (l) => (l.target as SimNode).y ?? 0);
      g.attr("transform", (d) => `translate(${d.x ?? 0},${d.y ?? 0})`);
    });

    const drag = d3
      .drag<SVGGElement, SimNode>()
      .on("start", (e, d) => {
        if (!e.active) sim.alphaTarget(0.25).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on("drag", (e, d) => {
        d.fx = e.x;
        d.fy = e.y;
      })
      .on("end", (e, d) => {
        if (!e.active) sim.alphaTarget(0);
        if (d.id !== "__alert") {
          d.fx = null;
          d.fy = null;
        }
      });
    g.call(drag);

    return () => {
      sim.stop();
      ro.disconnect();
    };
  }, [graph, onSelectAction, reduceMotion]);

  return (
    <div ref={wrapRef} style={{ position: "absolute", inset: 0 }}>
      <svg ref={svgRef} role="img" aria-label="Swarm blast-radius and isolate plan" />
      {tip && (
        <div className="tooltip" style={{ left: tip.x, top: tip.y }}>
          <div className="t-name">{tip.n.id === "__aegis" ? "AEGIS orchestrator" : tip.n.label}</div>
          <div className="t-row">
            {tip.n.kind}
            {tip.n.verdict ? ` · ${tip.n.verdict}` : ""}
            {tip.n.critical ? " · crown-jewel" : ""}
            {tip.n.reached ? " · reached" : ""}
          </div>
          {tip.n.action && <div className="t-row">proposed: {tip.n.action.action_type} — click to review</div>}
        </div>
      )}
    </div>
  );
}
