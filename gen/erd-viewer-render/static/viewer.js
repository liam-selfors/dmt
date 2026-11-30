// ERD viewer rendering: pure functions over JSON plus init(document) wiring.

const UNIT = {right: [1, 0], left: [-1, 0], bottom: [0, 1], top: [0, -1]};
const MODES = ["keys", "all", "none"];
const SHOW = {
  all: () => true,
  keys: (c) => Boolean(c.pk || c.fk || c.unique),
  none: () => false,
};

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

function distinctSorted(ids) {
  return [...new Set(ids)].sort();
}

function classList(parts) {
  return parts.filter(Boolean).join(" ");
}

function wholeFit(layout, viewport) {
  return fitTransform({w: layout.width, h: layout.height}, viewport, 40);
}

function sideToward(p, q) {
  if (q[0] > p[0]) return "right";
  if (q[0] < p[0]) return "left";
  if (q[1] > p[1]) return "bottom";
  return "top";
}

export function fitTransform(bounds, viewport, padding = 40) {
  const {x: bx = 0, y: by = 0} = bounds;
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
  const bx = -margin;
  const by = -margin;
  const bw = viewport.w + 2 * margin;
  const bh = viewport.h + 2 * margin;
  return Object.keys(layout.positions).filter((id) => {
    const p = layout.positions[id];
    const ax = p.x * s + transform.tx;
    const ay = p.y * s + transform.ty;
    const aw = p.w * s;
    const ah = p.h * s;
    return ax < bx + bw && ax + aw > bx && ay < by + bh && ay + ah > by;
  }).sort();
}

export function minimapRect(layout, transform, viewport) {
  const k = Math.min(160 / (layout.width || 1), 120 / (layout.height || 1));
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
  const [ux, uy] = UNIT[side];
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
    d += ` M ${cx + 4} ${cy} A 4 4 0 1 0 ${cx - 4} ${cy} A 4 4 0 1 0 ${cx + 4} ${cy}`;
  }
  return d;
}

export function areaColor(name) {
  if (name === null) return "#ffffff";
  let sum = 0;
  for (let i = 0; i < name.length; i += 1) sum += name.charCodeAt(i);
  return `hsl(${(sum * 37) % 360}, 55%, 92%)`;
}

export function changeClass(change) {
  return ["added", "changed", "dropped"].includes(change) ? `chg-${change}` : "";
}

export function escapeXml(text) {
  return String(text)
    .split("&").join("&amp;")
    .split("<").join("&lt;")
    .split(">").join("&gt;")
    .split("\"").join("&quot;")
    .split("'").join("&#39;");
}

export function nodeSvg(node, pos, columnMode, cls) {
  const e = escapeXml;
  const klass = classList(["dmt-node", changeClass(node.change), cls]);
  let out = `<g class="${e(klass)}" data-id="${e(node.id)}" transform="${e(`translate(${pos.x} ${pos.y})`)}">`;
  out += `<rect width="${e(pos.w)}" height="${e(pos.h)}" fill="${e(areaColor(node.subject_area))}"/>`;
  out += `<text class="dmt-title" x="8" y="20">${e(node.name)}</text>`;
  node.columns.filter(SHOW[columnMode]).forEach((c, i) => {
    const glyph = c.pk ? "🔑 " : (c.fk ? "🔗 " : "");
    out += `<text class="dmt-col" x="8" y="${e(42 + 18 * i)}">${glyph}${e(c.name)} ${e(c.type)}</text>`;
  });
  return `${out}</g>`;
}

export function edgeSvg(edge, route) {
  const e = escapeXml;
  const klass = classList(["dmt-edge", changeClass(edge.change)]);
  const d = route.map((p, i) => `${i === 0 ? "M" : "L"} ${p[0]} ${p[1]}`).join(" ");
  const p0 = route[0];
  const pn = route[route.length - 1];
  const source = crowFoot(p0[0], p0[1], sideToward(p0, route[1]),
    edge.cardinality === "one_to_one" ? "one" : "many", false);
  const target = crowFoot(pn[0], pn[1], sideToward(pn, route[route.length - 2]), "one", edge.optional);
  return `<g class="${e(klass)}" data-id="${e(edge.id)}"><path d="${e(d)}"/>`
    + `<path class="dmt-marker" d="${e(source)}"/><path class="dmt-marker" d="${e(target)}"/></g>`;
}

export function sceneSvg(data, state) {
  const e = escapeXml;
  const L = data.layouts[state.mode];
  const t = state.transform;
  const inView = new Set(visibleIds(L, t, state.viewport));
  const drawn = new Set(data.graph.nodes
    .map((n) => n.id)
    .filter((id) => inView.has(id) && (state.visible === null || state.visible.includes(id))));
  const highlighted = new Set(state.highlight);
  const dimming = state.highlight.length > 0;
  let out = `<svg class="dmt-viewer" width="${e(state.viewport.w)}" height="${e(state.viewport.h)}">`
    + `<g transform="${e(`translate(${t.tx} ${t.ty}) scale(${t.scale})`)}">`;
  data.graph.edges
    .filter((edge) => drawn.has(edge.source) && drawn.has(edge.target))
    .forEach((edge) => { out += edgeSvg(edge, L.routes[edge.id]); });
  data.graph.nodes
    .filter((node) => drawn.has(node.id))
    .forEach((node) => {
      const cls = dimming ? (highlighted.has(node.id) ? "dmt-highlight" : "dmt-dim") : "";
      out += nodeSvg(node, L.positions[node.id], state.mode, cls);
    });
  return `${out}</g></svg>`;
}

export function minimapSvg(data, state) {
  const e = escapeXml;
  const L = data.layouts[state.mode];
  const r = minimapRect(L, state.transform, state.viewport);
  const k = r.k;
  let out = "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">";
  data.graph.nodes
    .filter((node) => hasOwn(L.positions, node.id))
    .forEach((node) => {
      const p = L.positions[node.id];
      out += `<rect x="${e(p.x * k)}" y="${e(p.y * k)}" width="${e(p.w * k)}" height="${e(p.h * k)}"/>`;
    });
  out += `<rect class="dmt-minimap-view" x="${e(r.x)}" y="${e(r.y)}" width="${e(r.w)}" height="${e(r.h)}"/>`;
  return `${out}</svg>`;
}

export function exportSvg(data, state) {
  const e = escapeXml;
  const L = data.layouts[state.mode];
  const w = L.width + 40;
  const h = L.height + 40;
  const drawn = new Set(data.graph.nodes
    .map((n) => n.id)
    .filter((id) => state.visible === null || state.visible.includes(id)));
  let out = `<svg xmlns="http://www.w3.org/2000/svg" width="${e(w)}" height="${e(h)}" viewBox="${e(`0 0 ${w} ${h}`)}">`
    + "<style>.dmt-node rect{stroke:#334e68}.dmt-edge path{fill:none;stroke:#627d98}text{font:12px sans-serif}</style>"
    + "<g transform=\"translate(20 20)\">";
  data.graph.edges
    .filter((edge) => drawn.has(edge.source) && drawn.has(edge.target))
    .forEach((edge) => { out += edgeSvg(edge, L.routes[edge.id]); });
  data.graph.nodes
    .filter((node) => drawn.has(node.id))
    .forEach((node) => { out += nodeSvg(node, L.positions[node.id], state.mode); });
  return `${out}</g></svg>`;
}

export function pointerOffset(clientX, clientY, rect) {
  return {x: clientX - rect.left, y: clientY - rect.top};
}

export function initialState(data, viewport) {
  const L = data.layouts.keys;
  return {
    mode: "keys",
    transform: fitTransform({w: L.width, h: L.height}, viewport, 40),
    viewport: {w: viewport.w, h: viewport.h},
    highlight: [],
    visible: null,
    fitted: true,
  };
}

export function reduce(state, event, data) {
  const next = JSON.parse(JSON.stringify(state));
  const L = data.layouts[state.mode];
  const s = state.transform.scale;
  const tx = state.transform.tx;
  const ty = state.transform.ty;
  const vw = state.viewport.w;
  const vh = state.viewport.h;
  switch (event.type) {
    case "resize":
      next.viewport = {w: event.w, h: event.h};
      if (state.fitted) next.transform = wholeFit(L, next.viewport);
      return next;
    case "fit": {
      const ids = (event.ids || []).filter((id) => hasOwn(L.positions, id));
      if (ids.length === 0) {
        next.transform = wholeFit(L, state.viewport);
        next.fitted = true;
        return next;
      }
      const ps = ids.map((id) => L.positions[id]);
      const x = Math.min(...ps.map((p) => p.x));
      const y = Math.min(...ps.map((p) => p.y));
      const w = Math.max(...ps.map((p) => p.x + p.w)) - x;
      const h = Math.max(...ps.map((p) => p.y + p.h)) - y;
      next.transform = fitTransform({x, y, w, h}, state.viewport, 40);
      next.fitted = false;
      return next;
    }
    case "wheel": {
      const f = event.deltaY < 0 ? 1.1 : 1 / 1.1;
      const s2 = Math.min(Math.max(s * f, 0.05), 4);
      next.transform = {
        scale: s2,
        tx: event.x - (event.x - tx) * s2 / s,
        ty: event.y - (event.y - ty) * s2 / s,
      };
      next.fitted = false;
      return next;
    }
    case "drag":
      next.transform = {scale: s, tx: tx + event.dx, ty: ty + event.dy};
      next.fitted = false;
      return next;
    case "center": {
      if (!hasOwn(L.positions, event.id)) return next;
      const p = L.positions[event.id];
      next.transform = {
        scale: s,
        tx: vw / 2 - (p.x + p.w / 2) * s,
        ty: vh / 2 - (p.y + p.h / 2) * s,
      };
      next.fitted = false;
      return next;
    }
    case "minimap": {
      const k = minimapRect(L, state.transform, state.viewport).k;
      next.transform = {
        scale: s,
        tx: vw / 2 - (event.x / k) * s,
        ty: vh / 2 - (event.y / k) * s,
      };
      next.fitted = false;
      return next;
    }
    case "highlight":
      next.highlight = distinctSorted(event.ids);
      return next;
    case "visible":
      next.visible = event.ids === null ? null : distinctSorted(event.ids);
      return next;
    case "columnMode":
      if (!MODES.includes(event.mode)) return next;
      next.mode = event.mode;
      if (state.fitted) next.transform = wholeFit(data.layouts[event.mode], state.viewport);
      return next;
    default:
      return next;
  }
}

export function init(document) {
  const win = document.defaultView;
  const data = JSON.parse(document.getElementById("dmt-data").textContent);
  const host = document.getElementById("dmt-erd");
  host.classList.add("dmt-viewer-host");
  const scene = document.createElement("div");
  scene.className = "dmt-scene";
  const mini = document.createElement("div");
  mini.className = "dmt-minimap-host";
  host.append(scene, mini);
  let state = initialState(data, {w: host.clientWidth, h: host.clientHeight});
  const select = (node, ev) => document.dispatchEvent(new win.CustomEvent("dmt:select",
    {detail: {id: node.getAttribute("data-id"), shift: ev.shiftKey}}));
  const draw = () => {
    scene.innerHTML = sceneSvg(data, state);
    mini.innerHTML = minimapSvg(data, state);
    scene.querySelectorAll(".dmt-node").forEach((node) => node.addEventListener("click", (ev) => select(node, ev)));
  };
  const update = (event) => {
    state = reduce(state, event, data);
    win.requestAnimationFrame(draw);
  };
  const onMove = (ev) => update({type: "drag", dx: ev.movementX, dy: ev.movementY});
  scene.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const o = pointerOffset(ev.clientX, ev.clientY, scene.getBoundingClientRect());
    update({type: "wheel", deltaY: ev.deltaY, x: o.x, y: o.y});
  }, {passive: false});
  scene.addEventListener("mousedown", (ev) => {
    ev.preventDefault();
    document.addEventListener("mousemove", onMove);
  });
  document.addEventListener("mouseup", () => document.removeEventListener("mousemove", onMove));
  mini.addEventListener("click", (ev) => {
    const o = pointerOffset(ev.clientX, ev.clientY, mini.getBoundingClientRect());
    update({type: "minimap", x: o.x, y: o.y});
  });
  new win.ResizeObserver(() => update({type: "resize", w: host.clientWidth, h: host.clientHeight})).observe(host);
  document.addEventListener("dmt:viewer", (ev) => update(ev.detail));
  document.addEventListener("dmt:export", () => {
    const blob = new win.Blob([exportSvg(data, state)], {type: "image/svg+xml"});
    const link = document.createElement("a");
    link.href = win.URL.createObjectURL(blob);
    link.download = "erd.svg";
    link.click();
  });
  draw();
}
