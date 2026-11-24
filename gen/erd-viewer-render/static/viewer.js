// ERD viewer rendering: pure functions over JSON plus init(document) wiring.

const SIDES = { right: [1, 0], left: [-1, 0], bottom: [0, 1], top: [0, -1] };
const CHANGES = ["added", "changed", "dropped"];
const COLUMN_MODES = ["keys", "all", "none"];
const SHOWN = {
  all: () => true,
  keys: (c) => Boolean(c.pk || c.fk || c.unique),
  none: () => false,
};

function sortedDistinct(ids) {
  return Array.from(new Set(ids)).sort();
}

function cloneState(state) {
  return JSON.parse(JSON.stringify(state));
}

function sideToward(p, q) {
  if (q[0] > p[0]) {
    return "right";
  }
  if (q[0] < p[0]) {
    return "left";
  }
  return q[1] > p[1] ? "bottom" : "top";
}

function classAttr(parts) {
  return escapeXml(parts.filter((part) => Boolean(part)).join(" "));
}

export function fitTransform(bounds, viewport, padding = 40) {
  const bx = bounds.x ?? 0;
  const by = bounds.y ?? 0;
  const bw = bounds.w || 1;
  const bh = bounds.h || 1;
  const scale = Math.min((viewport.w - 2 * padding) / bw, (viewport.h - 2 * padding) / bh, 2);
  return {
    scale,
    tx: (viewport.w - bw * scale) / 2 - bx * scale,
    ty: (viewport.h - bh * scale) / 2 - by * scale,
  };
}

export function visibleIds(layout, transform, viewport, margin = 100) {
  const s = transform.scale;
  const b = { x: -margin, y: -margin, w: viewport.w + 2 * margin, h: viewport.h + 2 * margin };
  return Object.keys(layout.positions)
    .filter((id) => {
      const p = layout.positions[id];
      const a = { x: p.x * s + transform.tx, y: p.y * s + transform.ty, w: p.w * s, h: p.h * s };
      return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
    })
    .sort();
}

export function minimapRect(layout, transform, viewport) {
  const W = layout.width || 1;
  const H = layout.height || 1;
  const k = Math.min(160 / W, 120 / H);
  const s = transform.scale;
  return {
    k,
    x: (-transform.tx / s) * k,
    y: (-transform.ty / s) * k,
    w: (viewport.w / s) * k,
    h: (viewport.h / s) * k,
  };
}

export function crowFoot(x, y, side, cardinality, optional) {
  const [ux, uy] = SIDES[side];
  let d;
  if (cardinality === "many") {
    const tx = x + 12 * ux;
    const ty = y + 12 * uy;
    d = `M ${tx} ${ty} L ${x - 6 * uy} ${y - 6 * ux} M ${tx} ${ty} L ${x} ${y} M ${tx} ${ty} L ${x + 6 * uy} ${y + 6 * ux}`;
  } else {
    const mx = x + 8 * ux;
    const my = y + 8 * uy;
    d = `M ${mx - 6 * uy} ${my - 6 * ux} L ${mx + 6 * uy} ${my + 6 * ux}`;
  }
  if (optional) {
    const cx = x + 20 * ux;
    const cy = y + 20 * uy;
    d = `${d} M ${cx + 4} ${cy} A 4 4 0 1 0 ${cx - 4} ${cy} A 4 4 0 1 0 ${cx + 4} ${cy}`;
  }
  return d;
}

export function areaColor(name) {
  if (name === null) {
    return "#ffffff";
  }
  let sum = 0;
  for (let i = 0; i < name.length; i += 1) {
    sum += name.charCodeAt(i);
  }
  return `hsl(${(sum * 37) % 360}, 55%, 92%)`;
}

export function changeClass(change) {
  return CHANGES.includes(change) ? `chg-${change}` : "";
}

export function escapeXml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function nodeSvg(node, pos, columnMode, cls) {
  const parts = [
    `<g class="${classAttr(["dmt-node", changeClass(node.change), cls])}" data-id="${escapeXml(node.id)}"`,
    ` transform="translate(${escapeXml(pos.x)} ${escapeXml(pos.y)})">`,
    `<rect width="${escapeXml(pos.w)}" height="${escapeXml(pos.h)}" fill="${escapeXml(areaColor(node.subject_area))}"/>`,
    `<text class="dmt-title" x="8" y="20">${escapeXml(node.name)}</text>`,
  ];
  node.columns.filter(SHOWN[columnMode]).forEach((col, i) => {
    const glyph = col.pk ? "🔑 " : col.fk ? "🔗 " : "";
    parts.push(
      `<text class="dmt-col" x="8" y="${escapeXml(42 + 18 * i)}">${escapeXml(`${glyph}${col.name} ${col.type}`)}</text>`,
    );
  });
  parts.push("</g>");
  return parts.join("");
}

export function edgeSvg(edge, route) {
  const d = route.map((p, i) => `${i === 0 ? "M" : "L"} ${p[0]} ${p[1]}`).join(" ");
  const p0 = route[0];
  const pn = route[route.length - 1];
  const source = crowFoot(
    p0[0],
    p0[1],
    sideToward(p0, route[1]),
    edge.cardinality === "one_to_one" ? "one" : "many",
    false,
  );
  const target = crowFoot(pn[0], pn[1], sideToward(pn, route[route.length - 2]), "one", edge.optional);
  return (
    `<g class="${classAttr(["dmt-edge", changeClass(edge.change)])}" data-id="${escapeXml(edge.id)}">` +
    `<path d="${escapeXml(d)}"/>` +
    `<path class="dmt-marker" d="${escapeXml(source)}"/>` +
    `<path class="dmt-marker" d="${escapeXml(target)}"/>` +
    "</g>"
  );
}

function drawGraph(data, state, layout, drawn, clsOf) {
  const edges = data.graph.edges
    .filter((e) => drawn.has(e.source) && drawn.has(e.target))
    .map((e) => edgeSvg(e, layout.routes[e.id]));
  const nodes = data.graph.nodes
    .filter((n) => drawn.has(n.id))
    .map((n) => nodeSvg(n, layout.positions[n.id], state.mode, clsOf(n.id)));
  return edges.join("") + nodes.join("");
}

function visibleFilter(state, ids) {
  return ids.filter((id) => state.visible === null || state.visible.includes(id));
}

export function sceneSvg(data, state) {
  const L = data.layouts[state.mode];
  const t = state.transform;
  const drawn = new Set(visibleFilter(state, visibleIds(L, t, state.viewport)));
  const clsOf = (id) =>
    state.highlight.length > 0 ? (state.highlight.includes(id) ? "dmt-highlight" : "dmt-dim") : "";
  return (
    `<svg class="dmt-viewer" width="${escapeXml(state.viewport.w)}" height="${escapeXml(state.viewport.h)}">` +
    `<g transform="translate(${escapeXml(t.tx)} ${escapeXml(t.ty)}) scale(${escapeXml(t.scale)})">` +
    drawGraph(data, state, L, drawn, clsOf) +
    "</g></svg>"
  );
}

export function minimapSvg(data, state) {
  const L = data.layouts[state.mode];
  const r = minimapRect(L, state.transform, state.viewport);
  const k = r.k;
  const rects = data.graph.nodes
    .filter((n) => Object.hasOwn(L.positions, n.id))
    .map((n) => {
      const p = L.positions[n.id];
      return `<rect x="${escapeXml(p.x * k)}" y="${escapeXml(p.y * k)}" width="${escapeXml(p.w * k)}" height="${escapeXml(p.h * k)}"/>`;
    });
  return (
    '<svg class="dmt-minimap" width="160" height="120">' +
    rects.join("") +
    `<rect class="dmt-minimap-view" x="${escapeXml(r.x)}" y="${escapeXml(r.y)}" width="${escapeXml(r.w)}" height="${escapeXml(r.h)}"/>` +
    "</svg>"
  );
}

export function exportSvg(data, state) {
  const L = data.layouts[state.mode];
  const w = escapeXml(L.width + 40);
  const h = escapeXml(L.height + 40);
  const drawn = new Set(visibleFilter(state, data.graph.nodes.map((n) => n.id)));
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
    "<style>.dmt-node rect{stroke:#334e68}.dmt-edge path{fill:none;stroke:#627d98}text{font:12px sans-serif}</style>" +
    '<g transform="translate(20 20)">' +
    drawGraph(data, state, L, drawn, () => "") +
    "</g></svg>"
  );
}

export function initialState(data, viewport) {
  const L = data.layouts.keys;
  return {
    mode: "keys",
    transform: fitTransform({ w: L.width, h: L.height }, viewport, 40),
    viewport: { w: viewport.w, h: viewport.h },
    highlight: [],
    visible: null,
  };
}

function fitAll(next, L) {
  next.transform = fitTransform({ w: L.width, h: L.height }, next.viewport, 40);
}

const HANDLERS = {
  resize(next, event) {
    next.viewport = { w: event.w, h: event.h };
  },
  fit(next, event, L) {
    const ids = (event.ids ?? []).filter((id) => Object.hasOwn(L.positions, id));
    if (ids.length === 0) {
      fitAll(next, L);
      return;
    }
    const ps = ids.map((id) => L.positions[id]);
    const x = Math.min(...ps.map((p) => p.x));
    const y = Math.min(...ps.map((p) => p.y));
    const x2 = Math.max(...ps.map((p) => p.x + p.w));
    const y2 = Math.max(...ps.map((p) => p.y + p.h));
    next.transform = fitTransform({ x, y, w: x2 - x, h: y2 - y }, next.viewport, 40);
  },
  wheel(next, event) {
    const { scale: s, tx, ty } = next.transform;
    const f = event.deltaY < 0 ? 1.1 : 1 / 1.1;
    const s2 = Math.min(4, Math.max(0.05, s * f));
    next.transform = {
      scale: s2,
      tx: event.x - ((event.x - tx) * s2) / s,
      ty: event.y - ((event.y - ty) * s2) / s,
    };
  },
  drag(next, event) {
    next.transform.tx = next.transform.tx + event.dx;
    next.transform.ty = next.transform.ty + event.dy;
  },
  center(next, event, L) {
    if (!Object.hasOwn(L.positions, event.id)) {
      return;
    }
    const p = L.positions[event.id];
    const s = next.transform.scale;
    next.transform.tx = next.viewport.w / 2 - (p.x + p.w / 2) * s;
    next.transform.ty = next.viewport.h / 2 - (p.y + p.h / 2) * s;
  },
  minimap(next, event, L) {
    const k = minimapRect(L, next.transform, next.viewport).k;
    const s = next.transform.scale;
    next.transform.tx = next.viewport.w / 2 - (event.x / k) * s;
    next.transform.ty = next.viewport.h / 2 - (event.y / k) * s;
  },
  highlight(next, event) {
    next.highlight = sortedDistinct(event.ids);
  },
  visible(next, event) {
    next.visible = event.ids === null ? null : sortedDistinct(event.ids);
  },
  columnMode(next, event) {
    if (COLUMN_MODES.includes(event.mode)) {
      next.mode = event.mode;
    }
  },
};

export function reduce(state, event, data) {
  const next = cloneState(state);
  if (Object.hasOwn(HANDLERS, event.type)) {
    HANDLERS[event.type](next, event, data.layouts[state.mode]);
  }
  return next;
}

export function init(document) {
  const data = JSON.parse(document.querySelector("#dmt-data").textContent);
  const host = document.querySelector("#dmt-erd");
  const scene = document.createElement("div");
  const mini = document.createElement("div");
  scene.className = "dmt-scene";
  mini.className = "dmt-minimap-host";
  host.append(scene, mini);
  let state = initialState(data, { w: host.clientWidth, h: host.clientHeight });

  const attach = (el) =>
    el.addEventListener("click", (e) =>
      document.dispatchEvent(
        new CustomEvent("dmt:select", { detail: { id: el.getAttribute("data-id"), shift: e.shiftKey } }),
      ),
    );
  const render = () => {
    scene.innerHTML = sceneSvg(data, state);
    mini.innerHTML = minimapSvg(data, state);
    scene.querySelectorAll(".dmt-node").forEach(attach);
  };
  const apply = (event) => {
    state = reduce(state, event, data);
    requestAnimationFrame(render);
  };

  scene.addEventListener("wheel", (e) => {
    e.preventDefault();
    apply({ type: "wheel", deltaY: e.deltaY, x: e.offsetX, y: e.offsetY });
  });
  const move = (e) => apply({ type: "drag", dx: e.movementX, dy: e.movementY });
  scene.addEventListener("mousedown", () => document.addEventListener("mousemove", move));
  document.addEventListener("mouseup", () => document.removeEventListener("mousemove", move));
  new ResizeObserver(() => apply({ type: "resize", w: host.clientWidth, h: host.clientHeight })).observe(host);
  mini.addEventListener("click", (e) => apply({ type: "minimap", x: e.offsetX, y: e.offsetY }));
  document.addEventListener("dmt:viewer", (e) => apply(e.detail));
  document.addEventListener("dmt:export", () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([exportSvg(data, state)], { type: "image/svg+xml" }));
    link.download = "erd.svg";
    link.click();
  });
  requestAnimationFrame(render);
}
