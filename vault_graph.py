"""Generate an Obsidian-style interactive graph from a vault map JSON."""

from __future__ import annotations

import argparse
import json
import webbrowser
from collections import defaultdict
from pathlib import Path


def build_graph(data: dict) -> dict:
    """Turn map documents/hyperlinks into force-graph nodes and links."""
    documents = data.get("documents") or {}
    hyperlinks = data.get("hyperlinks") or []

    degree = defaultdict(int)
    links = []
    seen = set()
    for edge in hyperlinks:
        source = edge.get("source")
        target = edge.get("indexed_target")
        if not source or not target:
            continue
        if source not in documents or target not in documents:
            continue
        key = tuple(sorted((source, target)))
        if key in seen:
            continue
        seen.add(key)
        links.append({"source": source, "target": target})
        degree[source] += 1
        degree[target] += 1

    nodes = []
    for name, info in documents.items():
        folder = info.get("folder") or Path(name).parent.as_posix()
        top = name.split("/", 1)[0] if "/" in name else folder or "root"
        nodes.append(
            {
                "id": name,
                "name": Path(name).stem,
                "path": name,
                "folder": folder,
                "group": top,
                "visits": int(info.get("visits") or 0),
                "degree": degree[name],
            }
        )

    return {
        "corpus": data.get("corpus", ""),
        "nodes": nodes,
        "links": links,
    }


def render_html(graph: dict) -> str:
    payload = json.dumps(graph, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Vault Graph</title>
  <style>
    :root {{
      --bg: #0b0d10;
      --panel: rgba(18, 22, 28, 0.92);
      --line: rgba(148, 163, 184, 0.18);
      --text: #e8edf5;
      --muted: #93a0b4;
      --accent: #7dd3c0;
      --danger: #f0a3a3;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      height: 100%;
      background: radial-gradient(1200px 700px at 15% 10%, #15202b 0%, var(--bg) 55%);
      color: var(--text);
      font-family: "Segoe UI", "IBM Plex Sans", sans-serif;
      overflow: hidden;
    }}
    #graph {{
      width: 100vw;
      height: 100vh;
      display: block;
    }}
    .hud {{
      position: fixed;
      z-index: 5;
      inset: 16px auto auto 16px;
      width: min(340px, calc(100vw - 32px));
      max-height: calc(100vh - 32px);
      overflow: auto;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 14px 14px 12px;
      backdrop-filter: blur(10px);
      box-shadow: 0 18px 50px rgba(0, 0, 0, 0.35);
    }}
    .hud h1 {{
      margin: 0 0 4px;
      font-size: 15px;
      font-weight: 650;
      letter-spacing: 0.02em;
    }}
    .hud .meta {{
      margin: 0 0 12px;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.35;
    }}
    .row {{
      display: flex;
      gap: 8px;
      margin-bottom: 8px;
    }}
    input[type="search"], button, select {{
      border-radius: 9px;
      border: 1px solid var(--line);
      background: rgba(255,255,255,0.03);
      color: var(--text);
      font: inherit;
      font-size: 13px;
    }}
    input[type="search"] {{
      flex: 1;
      padding: 8px 10px;
      outline: none;
    }}
    input[type="search"]:focus {{
      border-color: rgba(125, 211, 192, 0.55);
    }}
    button {{
      padding: 8px 10px;
      cursor: pointer;
    }}
    button:hover {{
      border-color: rgba(125, 211, 192, 0.45);
      color: var(--accent);
    }}
    .toggles {{
      display: grid;
      gap: 6px;
      margin: 10px 0 4px;
      font-size: 12px;
      color: var(--muted);
    }}
    .toggles label {{
      display: flex;
      align-items: center;
      gap: 8px;
      cursor: pointer;
    }}
    details.settings {{
      margin-top: 12px;
      border-top: 1px solid var(--line);
      padding-top: 10px;
    }}
    details.settings > summary {{
      cursor: pointer;
      list-style: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.03em;
      text-transform: uppercase;
      color: var(--muted);
      user-select: none;
    }}
    details.settings > summary::-webkit-details-marker {{ display: none; }}
    details.settings > summary::after {{
      content: "+";
      color: var(--accent);
      font-size: 14px;
    }}
    details.settings[open] > summary::after {{ content: "–"; }}
    .force-grid {{
      display: grid;
      gap: 10px;
      margin-top: 12px;
    }}
    .force-row {{
      display: grid;
      gap: 4px;
    }}
    .force-row header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      font-size: 12px;
      color: var(--muted);
    }}
    .force-row header strong {{
      color: var(--text);
      font-variant-numeric: tabular-nums;
      font-weight: 600;
    }}
    .force-row input[type="range"] {{
      width: 100%;
      accent-color: var(--accent);
      cursor: pointer;
    }}
    .force-actions {{
      display: flex;
      gap: 8px;
      margin-top: 4px;
    }}
    .force-actions button {{
      flex: 1;
    }}
    #legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 10px;
    }}
    .chip {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 3px 8px;
      border-radius: 999px;
      border: 1px solid var(--line);
      font-size: 11px;
      color: var(--muted);
      cursor: pointer;
      user-select: none;
    }}
    .chip.active {{
      color: var(--text);
      border-color: rgba(125, 211, 192, 0.45);
    }}
    .dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
    }}
    #detail {{
      position: fixed;
      z-index: 5;
      right: 16px;
      top: 16px;
      width: min(320px, calc(100vw - 32px));
      max-height: calc(100vh - 32px);
      overflow: auto;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 14px;
      backdrop-filter: blur(10px);
      box-shadow: 0 18px 50px rgba(0, 0, 0, 0.35);
      display: none;
    }}
    #detail h2 {{
      margin: 0 0 6px;
      font-size: 16px;
    }}
    #detail .path {{
      color: var(--muted);
      font-size: 12px;
      word-break: break-word;
      margin-bottom: 10px;
    }}
    #detail .stats {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-bottom: 12px;
    }}
    #detail .stat {{
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 8px;
      font-size: 12px;
    }}
    #detail .stat strong {{
      display: block;
      font-size: 16px;
      margin-top: 2px;
    }}
    #neighbors {{
      list-style: none;
      margin: 0;
      padding: 0;
    }}
    #neighbors li {{
      padding: 6px 0;
      border-top: 1px solid var(--line);
      font-size: 12px;
      cursor: pointer;
      color: var(--muted);
    }}
    #neighbors li:hover {{
      color: var(--accent);
    }}
    .hint {{
      position: fixed;
      left: 50%;
      bottom: 16px;
      transform: translateX(-50%);
      z-index: 4;
      color: var(--muted);
      font-size: 12px;
      background: rgba(11, 13, 16, 0.7);
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 6px 12px;
      pointer-events: none;
    }}
  </style>
  <script src="https://unpkg.com/d3@7.9.0/dist/d3.min.js"></script>
  <script src="https://unpkg.com/force-graph@1.49.0/dist/force-graph.min.js"></script>
</head>
<body>
  <div class="hud">
    <h1>Vault Graph</h1>
    <p class="meta" id="summary">Loading…</p>
    <div class="row">
      <input id="search" type="search" placeholder="Search notes…" autocomplete="off" />
      <button id="clearFocus" type="button" title="Clear focus">Clear</button>
    </div>
    <div class="toggles">
      <label><input id="hideOrphans" type="checkbox" checked /> Hide unlinked notes</label>
      <label><input id="freeze" type="checkbox" /> Freeze layout</label>
    </div>
    <details class="settings" open>
      <summary>Force settings</summary>
      <div class="force-grid">
        <div class="force-row">
          <header><span>Repulsion</span><strong id="val-repulsion">120</strong></header>
          <input id="force-repulsion" type="range" min="0" max="800" step="5" value="120" />
        </div>
        <div class="force-row">
          <header><span>Gravity</span><strong id="val-gravity">0.15</strong></header>
          <input id="force-gravity" type="range" min="0" max="1" step="0.01" value="0.15" />
        </div>
        <div class="force-row">
          <header><span>Link distance</span><strong id="val-linkDistance">40</strong></header>
          <input id="force-linkDistance" type="range" min="5" max="200" step="1" value="40" />
        </div>
        <div class="force-row">
          <header><span>Link strength</span><strong id="val-linkStrength">0.40</strong></header>
          <input id="force-linkStrength" type="range" min="0" max="1" step="0.01" value="0.40" />
        </div>
        <div class="force-row">
          <header><span>Collision</span><strong id="val-collision">8</strong></header>
          <input id="force-collision" type="range" min="0" max="40" step="1" value="8" />
        </div>
        <div class="force-row">
          <header><span>Friction</span><strong id="val-friction">0.40</strong></header>
          <input id="force-friction" type="range" min="0" max="0.95" step="0.01" value="0.40" />
        </div>
        <div class="force-row">
          <header><span>Node size</span><strong id="val-nodeSize">5</strong></header>
          <input id="force-nodeSize" type="range" min="1" max="20" step="0.5" value="5" />
        </div>
        <div class="force-row">
          <header><span>Size by neighbors</span><strong id="val-degreeScale">1.00</strong></header>
          <input id="force-degreeScale" type="range" min="0" max="5" step="0.05" value="1" />
        </div>
        <div class="force-actions">
          <button id="force-reheat" type="button">Reheat</button>
          <button id="force-reset" type="button">Reset</button>
        </div>
      </div>
    </details>
    <div id="legend"></div>
  </div>
  <aside id="detail">
    <h2 id="detailTitle"></h2>
    <div class="path" id="detailPath"></div>
    <div class="stats">
      <div class="stat">Links<strong id="detailDegree">0</strong></div>
      <div class="stat">Visits<strong id="detailVisits">0</strong></div>
    </div>
    <div class="meta" style="margin-bottom:6px">Neighbors</div>
    <ul id="neighbors"></ul>
  </aside>
  <div class="hint">Drag nodes · scroll to zoom · click a note to focus its neighborhood</div>
  <div id="graph"></div>
  <script>
    const DATA = {payload};

    const COLORS = {{
      Locations: "#5b8def",
      Rules: "#7dd3c0",
      Items: "#e0b35a",
      Magic: "#c084fc",
      Races: "#f472b6",
      "Session Logs": "#94a3b8",
      Materials: "#fb923c",
    }};
    const fallbackPalette = ["#67e8f9", "#a3e635", "#fda4af", "#fcd34d", "#86efac", "#93c5fd"];

    function colorFor(group) {{
      if (COLORS[group]) return COLORS[group];
      let hash = 0;
      for (let i = 0; i < group.length; i++) hash = (hash * 31 + group.charCodeAt(i)) >>> 0;
      return fallbackPalette[hash % fallbackPalette.length];
    }}

    const byId = new Map(DATA.nodes.map(n => [n.id, n]));
    const adjacency = new Map(DATA.nodes.map(n => [n.id, new Set()]));
    for (const link of DATA.links) {{
      adjacency.get(link.source)?.add(link.target);
      adjacency.get(link.target)?.add(link.source);
    }}

    const groups = [...new Set(DATA.nodes.map(n => n.group))].sort();
    const hiddenGroups = new Set();
    let focusedId = null;
    let hoverId = null;

    const summary = document.getElementById("summary");
    summary.textContent = `${{DATA.nodes.length}} notes · ${{DATA.links.length}} links`;

    const legend = document.getElementById("legend");
    for (const group of groups) {{
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip active";
      chip.dataset.group = group;
      chip.innerHTML = `<span class="dot" style="background:${{colorFor(group)}}"></span>${{group}}`;
      chip.addEventListener("click", () => {{
        if (hiddenGroups.has(group)) hiddenGroups.delete(group);
        else hiddenGroups.add(group);
        chip.classList.toggle("active", !hiddenGroups.has(group));
        refreshGraph();
      }});
      legend.appendChild(chip);
    }}

    function visibleGraph() {{
      const hideOrphans = document.getElementById("hideOrphans").checked;
      const nodes = DATA.nodes.filter(n => {{
        if (hiddenGroups.has(n.group)) return false;
        if (hideOrphans && n.degree === 0) return false;
        return true;
      }});
      const keep = new Set(nodes.map(n => n.id));
      const links = DATA.links.filter(l => keep.has(l.source) && keep.has(l.target));
      return {{ nodes: nodes.map(n => ({{ ...n }})), links: links.map(l => ({{ ...l }})) }};
    }}

    function neighborSet(id) {{
      const set = new Set([id]);
      for (const n of adjacency.get(id) || []) set.add(n);
      return set;
    }}

    function showDetail(node) {{
      const panel = document.getElementById("detail");
      panel.style.display = "block";
      document.getElementById("detailTitle").textContent = node.name;
      document.getElementById("detailPath").textContent = node.path;
      document.getElementById("detailDegree").textContent = node.degree;
      document.getElementById("detailVisits").textContent = node.visits;
      const list = document.getElementById("neighbors");
      list.innerHTML = "";
      const neighbors = [...(adjacency.get(node.id) || [])]
        .map(id => byId.get(id))
        .filter(Boolean)
        .sort((a, b) => a.name.localeCompare(b.name));
      if (!neighbors.length) {{
        const empty = document.createElement("li");
        empty.textContent = "No linked notes";
        empty.style.cursor = "default";
        list.appendChild(empty);
        return;
      }}
      for (const n of neighbors) {{
        const li = document.createElement("li");
        li.textContent = n.name;
        li.title = n.path;
        li.addEventListener("click", () => focusNode(n.id, true));
        list.appendChild(li);
      }}
    }}

    function focusNode(id, zoom = false) {{
      focusedId = id;
      const node = byId.get(id);
      if (!node) return;
      showDetail(node);
      Graph.nodeColor(Graph.nodeColor());
      Graph.linkColor(Graph.linkColor());
      Graph.linkWidth(Graph.linkWidth());
      if (zoom) {{
        const graphNode = Graph.graphData().nodes.find(n => n.id === id);
        if (graphNode) Graph.centerAt(graphNode.x, graphNode.y, 700);
        Graph.zoom(3.2, 700);
      }}
    }}

    function clearFocus() {{
      focusedId = null;
      document.getElementById("detail").style.display = "none";
      Graph.nodeColor(Graph.nodeColor());
      Graph.linkColor(Graph.linkColor());
      Graph.linkWidth(Graph.linkWidth());
    }}

    const Graph = ForceGraph()(document.getElementById("graph"))
      .backgroundColor("rgba(0,0,0,0)")
      .nodeId("id")
      .nodeLabel(n => `${{n.name}}\\n${{n.path}}`)
      .nodeRelSize(5)
      .nodeVal(n => 1)
      .nodeColor(n => {{
        const base = colorFor(n.group);
        if (!focusedId && !hoverId) return base;
        const active = focusedId || hoverId;
        const keep = neighborSet(active);
        if (keep.has(n.id)) return base;
        return "rgba(120,130,150,0.12)";
      }})
      .linkColor(l => {{
        const s = typeof l.source === "object" ? l.source.id : l.source;
        const t = typeof l.target === "object" ? l.target.id : l.target;
        if (!focusedId && !hoverId) return "rgba(148,163,184,0.22)";
        const active = focusedId || hoverId;
        const keep = neighborSet(active);
        if (keep.has(s) && keep.has(t) && (s === active || t === active)) {{
          return "rgba(125, 211, 192, 0.75)";
        }}
        return "rgba(148,163,184,0.05)";
      }})
      .linkWidth(l => {{
        const s = typeof l.source === "object" ? l.source.id : l.source;
        const t = typeof l.target === "object" ? l.target.id : l.target;
        if (!focusedId && !hoverId) return 1;
        const active = focusedId || hoverId;
        return (s === active || t === active) ? 2.2 : 0.4;
      }})
      .linkDirectionalParticles(0)
      .cooldownTicks(180)
      .d3Force("center", null)
      .d3Force("x", d3.forceX(0).strength(0.15))
      .d3Force("y", d3.forceY(0).strength(0.15))
      .d3Force("collide", d3.forceCollide(8).strength(0.7))
      .onNodeHover(node => {{
        hoverId = node ? node.id : null;
        Graph.nodeColor(Graph.nodeColor());
        Graph.linkColor(Graph.linkColor());
        Graph.linkWidth(Graph.linkWidth());
      }})
      .onNodeClick(node => focusNode(node.id, true))
      .onBackgroundClick(clearFocus);

    const FORCE_DEFAULTS = {{
      repulsion: 120,
      gravity: 0.15,
      linkDistance: 40,
      linkStrength: 0.40,
      collision: 8,
      friction: 0.40,
      nodeSize: 5,
      degreeScale: 1,
    }};

    function readForces() {{
      return {{
        repulsion: Number(document.getElementById("force-repulsion").value),
        gravity: Number(document.getElementById("force-gravity").value),
        linkDistance: Number(document.getElementById("force-linkDistance").value),
        linkStrength: Number(document.getElementById("force-linkStrength").value),
        collision: Number(document.getElementById("force-collision").value),
        friction: Number(document.getElementById("force-friction").value),
        nodeSize: Number(document.getElementById("force-nodeSize").value),
        degreeScale: Number(document.getElementById("force-degreeScale").value),
      }};
    }}

    function formatForce(key, value) {{
      if (
        key === "gravity" ||
        key === "linkStrength" ||
        key === "friction" ||
        key === "degreeScale" ||
        key === "nodeSize"
      ) {{
        return Number.isInteger(value) ? String(value) : value.toFixed(2);
      }}
      return String(Math.round(value));
    }}

    function nodeVolume(degree, degreeScale) {{
      return Math.max(0.2, 1 + degreeScale * Math.sqrt(Math.max(0, degree || 0)));
    }}

    function syncForceLabels(forces) {{
      for (const [key, value] of Object.entries(forces)) {{
        const el = document.getElementById(`val-${{key}}`);
        if (el) el.textContent = formatForce(key, value);
      }}
    }}

    function applyForces(reheat = true) {{
      const forces = readForces();
      syncForceLabels(forces);

      Graph.nodeRelSize(forces.nodeSize);
      Graph.nodeVal(n => nodeVolume(n.degree, forces.degreeScale));

      const charge = Graph.d3Force("charge");
      if (charge) charge.strength(-Math.abs(forces.repulsion));

      const pullX = Graph.d3Force("x");
      const pullY = Graph.d3Force("y");
      if (pullX) pullX.strength(forces.gravity);
      if (pullY) pullY.strength(forces.gravity);

      const link = Graph.d3Force("link");
      if (link) {{
        link.distance(forces.linkDistance);
        link.strength(forces.linkStrength);
      }}

      if (forces.collision <= 0) {{
        Graph.d3Force("collide", null);
      }} else {{
        let collide = Graph.d3Force("collide");
        if (!collide) {{
          collide = d3.forceCollide().strength(0.7);
          Graph.d3Force("collide", collide);
        }}
        collide.radius(n => {{
          const visual = forces.nodeSize * Math.cbrt(nodeVolume(n.degree, forces.degreeScale));
          return forces.collision + visual;
        }});
      }}

      Graph.d3VelocityDecay(forces.friction);
      if (reheat) {{
        Graph.d3ReheatSimulation();
        if (document.getElementById("freeze").checked) {{
          document.getElementById("freeze").checked = false;
          Graph.resumeAnimation();
        }}
      }}
    }}

    function setForceInputs(forces) {{
      document.getElementById("force-repulsion").value = forces.repulsion;
      document.getElementById("force-gravity").value = forces.gravity;
      document.getElementById("force-linkDistance").value = forces.linkDistance;
      document.getElementById("force-linkStrength").value = forces.linkStrength;
      document.getElementById("force-collision").value = forces.collision;
      document.getElementById("force-friction").value = forces.friction;
      document.getElementById("force-nodeSize").value = forces.nodeSize;
      document.getElementById("force-degreeScale").value = forces.degreeScale;
      syncForceLabels(forces);
    }}

    function refreshGraph() {{
      const next = visibleGraph();
      Graph.graphData(next);
      applyForces(true);
      summary.textContent = `${{next.nodes.length}} notes · ${{next.links.length}} links` +
        (DATA.corpus ? ` · ${{DATA.corpus}}` : "");
    }}

    for (const id of [
      "force-repulsion",
      "force-gravity",
      "force-linkDistance",
      "force-linkStrength",
      "force-collision",
      "force-friction",
      "force-nodeSize",
      "force-degreeScale",
    ]) {{
      document.getElementById(id).addEventListener("input", () => applyForces(true));
    }}
    document.getElementById("force-reheat").addEventListener("click", () => applyForces(true));
    document.getElementById("force-reset").addEventListener("click", () => {{
      setForceInputs(FORCE_DEFAULTS);
      applyForces(true);
    }});

    document.getElementById("hideOrphans").addEventListener("change", refreshGraph);
    document.getElementById("freeze").addEventListener("change", (e) => {{
      if (e.target.checked) Graph.pauseAnimation();
      else Graph.resumeAnimation();
    }});
    document.getElementById("clearFocus").addEventListener("click", clearFocus);

    const search = document.getElementById("search");
    search.addEventListener("keydown", (e) => {{
      if (e.key !== "Enter") return;
      const q = search.value.trim().toLowerCase();
      if (!q) return;
      const hit = DATA.nodes.find(n =>
        n.name.toLowerCase().includes(q) || n.path.toLowerCase().includes(q)
      );
      if (!hit) {{
        search.style.borderColor = "var(--danger)";
        return;
      }}
      search.style.borderColor = "";
      if (hiddenGroups.has(hit.group)) {{
        hiddenGroups.delete(hit.group);
        [...legend.children].forEach(chip => {{
          if (chip.dataset.group === hit.group) chip.classList.add("active");
        }});
        refreshGraph();
      }}
      if (document.getElementById("hideOrphans").checked && hit.degree === 0) {{
        document.getElementById("hideOrphans").checked = false;
        refreshGraph();
      }}
      setTimeout(() => focusNode(hit.id, true), 50);
    }});

    refreshGraph();
    window.addEventListener("resize", () => {{
      Graph.width(window.innerWidth).height(window.innerHeight);
    }});
  </script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build an Obsidian-style interactive graph from a vault map JSON."
    )
    parser.add_argument(
        "map_path",
        nargs="?",
        default="vault-map.json",
        help="Path to vault map JSON (default: vault-map.json)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="vault-graph.html",
        help="Output HTML path (default: vault-graph.html)",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Write the HTML without opening a browser",
    )
    args = parser.parse_args()

    map_path = Path(args.map_path)
    if not map_path.is_file():
        raise SystemExit(f"Map not found: {map_path}")

    data = json.loads(map_path.read_text(encoding="utf-8"))
    graph = build_graph(data)
    out = Path(args.output)
    out.write_text(render_html(graph), encoding="utf-8")
    print(f"Wrote {out.resolve()} ({len(graph['nodes'])} nodes, {len(graph['links'])} links)")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
