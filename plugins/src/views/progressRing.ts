/** SVG progress ring: a circular indicator showing workflow completion.
 *  Core 4 stages: Converted → Read → Deep Read → Wiki Ingested.
 *  Translation and Audit are bonus badges, not part of the ring.
 */

export function renderProgressRing(
  container: HTMLElement,
  rec: {
    conversion_status?: string;
    reading_status?: string;
    deep_read_status?: string;
    wiki_status?: string;
  },
  size = 20
) {
  const stages = [
    { key: "conv", done: rec.conversion_status === "converted" || rec.conversion_status === "checked" },
    { key: "read", done: !!(rec.reading_status && rec.reading_status !== "unread") },
    { key: "deep", done: rec.deep_read_status === "completed" },
    { key: "wiki", done: rec.wiki_status === "ingested" },
  ];
  const done = stages.filter((s) => s.done).length;
  const total = stages.length;
  const pct = total > 0 ? done / total : 0;
  const circumference = 2 * Math.PI * 8; // radius 8
  const dashOffset = circumference * (1 - pct);

  // Color gradient: grey→yellow→orange→green
  let color = "#757575";
  if (pct >= 1) color = "#2e7d32";
  else if (pct >= 0.75) color = "#f9a825";
  else if (pct >= 0.5) color = "#e65100";
  else if (pct > 0) color = "#1565c0";

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttr("width", String(size));
  svg.setAttr("height", String(size));
  svg.setAttr("viewBox", "0 0 20 20");
  svg.style.marginRight = "6px";
  svg.style.verticalAlign = "middle";

  // Background circle
  const bg = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  bg.setAttr("cx", "10");
  bg.setAttr("cy", "10");
  bg.setAttr("r", "8");
  bg.setAttr("fill", "none");
  bg.setAttr("stroke", "var(--background-modifier-border)");
  bg.setAttr("stroke-width", "2");
  svg.appendChild(bg);

  // Progress arc
  const arc = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  arc.setAttr("cx", "10");
  arc.setAttr("cy", "10");
  arc.setAttr("r", "8");
  arc.setAttr("fill", "none");
  arc.setAttr("stroke", color);
  arc.setAttr("stroke-width", "2");
  arc.setAttr("stroke-linecap", "round");
  arc.setAttr("stroke-dasharray", String(circumference));
  arc.setAttr("stroke-dashoffset", String(dashOffset));
  arc.setAttr("transform", "rotate(-90 10 10)");
  svg.appendChild(arc);

  // Text in center
  const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
  text.setAttr("x", "10");
  text.setAttr("y", "11");
  text.setAttr("text-anchor", "middle");
  text.setAttr("font-size", "6");
  text.setAttr("fill", "var(--text-muted)");
  text.textContent = `${done}/${total}`;
  svg.appendChild(text);

  container.appendChild(svg);
}
