"use client";

import cytoscape from "cytoscape";
import { Maximize, Minus, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { EntityPanel, type Picked } from "@/components/entity-panel";
import type { Graph } from "@/lib/types";

const COLORS = { account: "#8fb0c6", device: "#fbbf24", ip: "#b79cf7", fraud: "#f0443e", focus: "#2dd4bf", alerts: "#fb923c" };
const MARGIN = 36;
const CONTROLS = [
  { label: "Zoom in", icon: Plus, by: 1.3 },
  { label: "Zoom out", icon: Minus, by: 1 / 1.3 },
  { label: "Show everything", icon: Maximize, by: 0 },
];

/** Who shares which device, IP address or payee. Point at a dot to see its links; click a dot to see everyone linked to it. */
export function NetworkGraph({ graph, height = 540 }: { graph: Graph; height?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const view = useRef<cytoscape.Core | null>(null);
  const [picked, setPicked] = useState<Picked | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const cy = cytoscape({
      container: box.current,
      elements: [
        ...graph.nodes.map((n) => ({
          data: { id: n.id, label: n.type === "account" ? n.label.replace("ACC", "…") : n.label, type: n.type, fraud: n.confirmed_fraud, focus: n.focus, customer: n.customer_id, alerts: n.alerts },
        })),
        ...graph.edges.map((e, i) => ({ data: { id: `e${i}`, source: e.source, target: e.target, kind: e.kind } })),
      ],
      style: [
        { selector: "node", style: { "font-size": 11, color: "#dbe7ee", "text-valign": "bottom", "text-margin-y": 4, "text-outline-color": "#0b1f33", "text-outline-width": 2, width: 20, height: 20, "background-color": COLORS.account } },
        { selector: "node[type = 'device']", style: { shape: "round-rectangle", "background-color": COLORS.device } },
        { selector: "node[type = 'ip']", style: { shape: "diamond", width: 24, height: 24, "background-color": COLORS.ip } },
        { selector: "node[alerts > 0]", style: { "border-width": 3, "border-color": COLORS.alerts } },
        { selector: "node[?fraud]", style: { label: "data(label)", "background-color": COLORS.fraud, width: 30, height: 30, "border-width": 0 } },
        { selector: "node[?focus]", style: { label: "data(label)", "background-color": COLORS.focus, width: 42, height: 42, "border-width": 5, "border-color": "#ffffff", "font-size": 13 } },
        { selector: "edge", style: { width: 1.5, "line-color": "#4d6f8c", "curve-style": "bezier" } },
        { selector: "edge[kind = 'PAID']", style: { "target-arrow-shape": "triangle", "target-arrow-color": "#4d6f8c" } },
        { selector: ".faded", style: { opacity: 0.15 } },
        { selector: "node.near", style: { label: "data(label)" } },
        { selector: "edge.near", style: { "line-color": "#dbe7ee", "target-arrow-color": "#dbe7ee", width: 2.5 } },
      ],
      layout: { name: "cose", animate: false, nodeRepulsion: () => 12000, idealEdgeLength: () => 70 },
      userZoomingEnabled: false, // the mouse wheel scrolls the page; the buttons zoom
    });
    // The layout comes out roughly square, so stretch it to fill the box.
    const b = cy.nodes().boundingBox();
    const stretch = Math.min(2.2, Math.max(1, cy.width() / cy.height() / (b.w / b.h)));
    cy.nodes().positions((n) => ({ x: n.position("x") * stretch, y: n.position("y") }));
    cy.fit(undefined, MARGIN);
    view.current = cy;

    cy.on("mouseover", "node", (ev) => {
      const near = ev.target.closedNeighborhood();
      cy.elements().not(near).addClass("faded");
      near.addClass("near");
    });
    cy.on("mouseout", "node", () => {
      cy.elements().removeClass("faded near");
      if (box.current) box.current.style.cursor = "";
    });
    cy.on("mouseover", "node", () => {
      if (box.current) box.current.style.cursor = "pointer";
    });
    cy.on("tap", "node", (ev) => {
      const [type, ...rest] = (ev.target.id() as string).split(":");
      setPicked({ type: type as Picked["type"], id: rest.join(":") });
    });
    return () => {
      view.current = null;
      cy.destroy();
    };
  }, [graph]);

  // Zooms by this much, or shows everything when it is 0.
  const zoom = (by: number) => {
    const cy = view.current;
    if (!cy) return;
    if (by) cy.zoom({ level: cy.zoom() * by, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
    else cy.fit(undefined, MARGIN);
  };
  const flagged = graph.nodes.filter((n) => n.confirmed_fraud).length;
  return (
    <div>
      <div className="relative">
        <div
          ref={box}
          role="img"
          aria-label={`Network of ${graph.nodes.length} linked entities, ${flagged} linked to confirmed fraud. A table on this page lists the risky ones.`}
          className="w-full overflow-hidden rounded-xl bg-sidebar"
          style={{ height }}
        />
        <div className="absolute top-3 right-3 z-10 flex flex-col overflow-hidden rounded-lg bg-sidebar-accent text-sidebar-foreground print:hidden">
          {CONTROLS.map(({ label, icon: Icon, by }) => (
            <button key={label} type="button" onClick={() => zoom(by)} aria-label={label} title={label} className="p-2 outline-none hover:bg-sidebar-border focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-inset">
              <Icon className="size-4" aria-hidden="true" />
            </button>
          ))}
        </div>
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground" aria-label="Legend">
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full" style={{ background: COLORS.focus }} />This customer</li>
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full" style={{ background: COLORS.account }} />Account</li>
        <li><span className="mr-1.5 inline-block size-2.5 rounded-sm" style={{ background: COLORS.device }} />Device</li>
        <li><span className="mr-1.5 inline-block size-2.5 rotate-45" style={{ background: COLORS.ip }} />IP address</li>
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full" style={{ background: COLORS.fraud }} />Confirmed fraud</li>
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full border-2 border-orange-400" />Has alerts</li>
      </ul>
      <p className="mt-1 text-sm text-muted-foreground print:hidden">Click any dot to see every account linked to it.</p>
      {graph.truncated && <p className="mt-1 text-sm text-muted-foreground">Only the riskiest links are shown, to keep the picture readable.</p>}
      {picked && <EntityPanel key={`${picked.type}:${picked.id}`} picked={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}
