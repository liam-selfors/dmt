// ERD viewer rendering: pure functions over JSON, plus init(document) wiring.

const SIDES = new Map([
  ["right", [1, 0]],
  ["left", [-1, 0]],
  ["bottom", [0, 1]],
  ["top", [0, -1]],
]);

const CHANGES = new Map([
  ["added", "chg-added"],
  ["changed", "chg-changed"],
  ["dropped", "chg-dropped"],
]);

const SHOWN = new Map([
  ["all", () => true],
  ["keys", (c) => Boolean(c.pk || c.fk || c.unique)],
  ["none", () => false],
]);

const MODES = ["keys", "all", "none"];

const EXPORT_STYLE =
  ".dmt-node rect{stroke:#334e68}.dmt-edge path{fill:none;stroke:#627d98}text{font:12px sans-serif}";

export function fitTransform(bounds, viewport, padding = 40) {
  const bx = bounds.x ?? 0;
  const by = bounds.y ?? 0;
  const bw = bounds.w === 0 ? 1 : bounds.w;
  const bh = bounds.h === 0 ? 1 : bounds.h;
  const scale = Math.min(
    (viewport.w - 2 * padding) / bw,
    (viewport.h - 2 * padding) / bh,
    2
  );
  return {
    scale,
    tx: (viewport.w - bw * scale) / 2 - bx * scale,
    ty: (viewport.h - bh * scale) / 2 - by * scale,
  };
}

export function visibleIds(layout, transform, viewport, margin = 100) {
  const s = transform.scale;
  const r = {
    x: -margin,
    y: -margin,
    w: viewport.w + 2 * margin,
    h: viewport.h + 2 * margin,
  };
  return Object.keys(layout.positions)
    .filter((id) => {
      const p = layout.positions[id];
      const a = {
        x: p.x * s + transform.tx,
        y: p.y * s + transform.ty,
        w: p.w * s,
        h: p.h * s,
      };
      return (
        a.x < r.x + r.w &&
        a.x + a.w > r.x &&
        a.y < r.y + r.h &&
        a.y + a.h > r.y
      );
    })
    .sort();
}

export function minimapRect(layout, transform, viewport) {
  const W = layout.width === 0 ? 1 : layout.width;
  const H = layout.height === 0 ? 1 : layout.height;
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
  const [ux, uy] = SIDES.get(side);
  let d;
  if (cardinality === "many") {
    const tx = x + 12 * ux;
    const ty = y + 12 * uy;
    d =
      `M ${tx} ${ty} L ${x - 6 * uy} ${y - 6 * ux} ` +
      `M ${tx} ${ty} L ${x} ${y} ` +
      `M ${tx} ${ty} L ${x + 6 * uy} ${y + 6 * ux}`;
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
  if (name == null) {
    return "#ffffff";
  }
  let sum = 0;
  for (let i = 0; i < name.length; i++) {
    sum += name.charCodeAt(i);
  }
  return `hsl(${(sum * 37) % 360}, 55%, 92%)`;
}

export function changeClass(change) {
  return CHANGES.get(change) ?? "";
}

export function escapeXml(text) {
  return String(text)
    .split("&").join("&amp;")
    .split("<").join("&lt;")
    .split(">").join("&gt;")
    .split('"').join("&quot;")
    .split("'").join("&#39;");
}

export function nodeSvg(node, pos, columnMode, cls) {
  const classes = ["dmt-node", changeClass(node.change), cls]
    .filter((c) => Boolean(c))
    .join(" ");
  const cols = node.columns.filter(SHOWN.get(columnMode));
  const colText = cols
    .map((c, i) => {
      const glyph = c.pk ? "\u{1F511} " : c.fk ? "\u{1F517} " : "";
      return (
        `<text class="dmt-col" x="8" y="${escapeXml(42 + 18 * i)}">` +
        `${escapeXml(`${glyph}${c.name} ${c.type}`)}</text>`
      );
    })
    .join("");
  return (
    `<g class="${escapeXml(classes)}" data-id="${escapeXml(node.id)}" ` +
    `transform="translate(${escapeXml(pos.x)} ${escapeXml(pos.y)})">` +
    `<rect width="${escapeXml(pos.w)}" height="${escapeXml(pos.h)}" ` +
    `fill="${escapeXml(areaColor(node.subject_area))}"/>` +
    `<text class="dmt-title" x="8" y="20">${escapeXml(node.name)}</text>` +
    colText +
    `</g>`
  );
}

export function edgeSvg(edge, route) {
  const toward = (p, q) =>
    q[0] > p[0] ? "right" : q[0] < p[0] ? "left" : q[1] > p[1] ? "bottom" : "top";
  const classes = ["dmt-edge", changeClass(edge.change)]
    .filter((c) => Boolean(c))
    .join(" ");
  const d = route
    .map((p, i) => `${i === 0 ? "M" : "L"} ${p[0]} ${p[1]}`)
    .join(" ");
  const first = route[0];
  const last = route[route.length - 1];
  const source = crowFoot(
    first[0],
    first[1],
    toward(first, route[1]),
    edge.cardinality === "one_to_one" ? "one" : "many",
    false
  );
  const target = crowFoot(
    last[0],
    last[1],
    toward(last, route[route.length - 2]),
    "one",
    edge.optional
  );
  return (
    `<g class="${escapeXml(classes)}" data-id="${escapeXml(edge.id)}">` +
    `<path d="${escapeXml(d)}"/>` +
    `<path class="dmt-marker" d="${escapeXml(source)}"/>` +
    `<path class="dmt-marker" d="${escapeXml(target)}"/>` +
    `</g>`
  );
}

export function sceneSvg(data, state) {
  const L = data.layouts[state.mode];
  const t = state.transform;
  const vp = state.viewport;
  const allowed = new Set(state.visible ?? []);
  const drawn = new Set(
    visibleIds(L, t, vp).filter((id) => state.visible === null || allowed.has(id))
  );
  const lit = new Set(state.highlight);
  const edges = data.graph.edges
    .filter((e) => drawn.has(e.source) && drawn.has(e.target))
    .map((e) => edgeSvg(e, L.routes[e.id]))
    .join("");
  const nodes = data.graph.nodes
    .filter((n) => drawn.has(n.id))
    .map((n) => {
      const cls =
        state.highlight.length > 0 ? (lit.has(n.id) ? "dmt-highlight" : "dmt-dim") : "";
      return nodeSvg(n, L.positions[n.id], state.mode, cls);
    })
    .join("");
  return (
    `<svg class="dmt-viewer" width="${escapeXml(vp.w)}" height="${escapeXml(vp.h)}">` +
    `<g transform="translate(${escapeXml(t.tx)} ${escapeXml(t.ty)}) scale(${escapeXml(t.scale)})">` +
    edges +
    nodes +
    `</g></svg>`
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
      return (
        `<rect x="${escapeXml(p.x * k)}" y="${escapeXml(p.y * k)}" ` +
        `width="${escapeXml(p.w * k)}" height="${escapeXml(p.h * k)}"/>`
      );
    })
    .join("");
  return (
    `<svg class="dmt-minimap" width="160" height="120">` +
    rects +
    `<rect class="dmt-minimap-view" x="${escapeXml(r.x)}" y="${escapeXml(r.y)}" ` +
    `width="${escapeXml(r.w)}" height="${escapeXml(r.h)}"/>` +
    `</svg>`
  );
}

export function exportSvg(data, state) {
  const L = data.layouts[state.mode];
  const W = L.width + 40;
  const H = L.height + 40;
  const allowed = new Set(state.visible ?? []);
  const isDrawn = (id) => state.visible === null || allowed.has(id);
  const edges = data.graph.edges
    .filter((e) => isDrawn(e.source) && isDrawn(e.target))
    .map((e) => edgeSvg(e, L.routes[e.id]))
    .join("");
  const nodes = data.graph.nodes
    .filter((n) => isDrawn(n.id))
    .map((n) => nodeSvg(n, L.positions[n.id], state.mode))
    .join("");
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${escapeXml(W)}" height="${escapeXml(H)}" ` +
    `viewBox="0 0 ${escapeXml(W)} ${escapeXml(H)}">` +
    `<style>${EXPORT_STYLE}</style>` +
    `<g transform="translate(20 20)">` +
    edges +
    nodes +
    `</g></svg>`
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

const HANDLERS = new Map([
  [
    "resize",
    (st, ev) => {
      st.viewport = { w: ev.w, h: ev.h };
    },
  ],
  [
    "fit",
    (st, ev, L) => {
      const ps = (ev.ids ?? [])
        .filter((id) => Object.hasOwn(L.positions, id))
        .map((id) => L.positions[id]);
      if (ps.length === 0) {
        st.transform = fitTransform({ w: L.width, h: L.height }, st.viewport, 40);
        return;
      }
      const x0 = Math.min(...ps.map((p) => p.x));
      const y0 = Math.min(...ps.map((p) => p.y));
      const x1 = Math.max(...ps.map((p) => p.x + p.w));
      const y1 = Math.max(...ps.map((p) => p.y + p.h));
      st.transform = fitTransform(
        { x: x0, y: y0, w: x1 - x0, h: y1 - y0 },
        st.viewport,
        40
      );
    },
  ],
  [
    "wheel",
    (st, ev) => {
      const { scale: s, tx, ty } = st.transform;
      const f = ev.deltaY < 0 ? 1.1 : 1 / 1.1;
      const s2 = Math.min(4, Math.max(0.05, s * f));
      st.transform = {
        scale: s2,
        tx: ev.x - (ev.x - tx) * s2 / s,
        ty: ev.y - (ev.y - ty) * s2 / s,
      };
    },
  ],
  [
    "drag",
    (st, ev) => {
      st.transform.tx = st.transform.tx + ev.dx;
      st.transform.ty = st.transform.ty + ev.dy;
    },
  ],
  [
    "center",
    (st, ev, L) => {
      if (!Object.hasOwn(L.positions, ev.id)) {
        return;
      }
      const p = L.positions[ev.id];
      const s = st.transform.scale;
      st.transform.tx = st.viewport.w / 2 - (p.x + p.w / 2) * s;
      st.transform.ty = st.viewport.h / 2 - (p.y + p.h / 2) * s;
    },
  ],
  [
    "minimap",
    (st, ev, L) => {
      const k = minimapRect(L, st.transform, st.viewport).k;
      const s = st.transform.scale;
      st.transform.tx = st.viewport.w / 2 - (ev.x / k) * s;
      st.transform.ty = st.viewport.h / 2 - (ev.y / k) * s;
    },
  ],
  [
    "highlight",
    (st, ev) => {
      st.highlight = [...new Set(ev.ids)].sort();
    },
  ],
  [
    "visible",
    (st, ev) => {
      st.visible = ev.ids === null ? null : [...new Set(ev.ids)].sort();
    },
  ],
  [
    "columnMode",
    (st, ev) => {
      if (MODES.includes(ev.mode)) {
        st.mode = ev.mode;
      }
    },
  ],
]);

export function reduce(state, event, data) {
  const next = JSON.parse(JSON.stringify(state));
  const handler = HANDLERS.get(event.type);
  if (handler === undefined) {
    return next;
  }
  handler(next, event, data.layouts[state.mode]);
  return next;
}

export function init(document) {
  const win = document.defaultView;
  const data = JSON.parse(document.querySelector("#dmt-data").textContent);
  const host = document.querySelector("#dmt-erd");
  const scene = document.createElement("div");
  const mini = document.createElement("div");
  scene.className = "dmt-scene";
  mini.className = "dmt-minimap-host";
  host.append(scene, mini);
  let state = initialState(data, { w: host.clientWidth, h: host.clientHeight });
  const select = (el) => (ev) =>
    document.dispatchEvent(
      new win.CustomEvent("dmt:select", {
        detail: { id: el.getAttribute("data-id"), shift: ev.shiftKey },
      })
    );
  const render = () => {
    scene.innerHTML = sceneSvg(data, state);
    mini.innerHTML = minimapSvg(data, state);
    scene
      .querySelectorAll(".dmt-node")
      .forEach((el) => el.addEventListener("click", select(el)));
  };
  const apply = (event) => {
    state = reduce(state, event, data);
    win.requestAnimationFrame(render);
  };
  scene.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    apply({ type: "wheel", deltaY: ev.deltaY, x: ev.offsetX, y: ev.offsetY });
  });
  const move = (ev) => apply({ type: "drag", dx: ev.movementX, dy: ev.movementY });
  scene.addEventListener("mousedown", () => document.addEventListener("mousemove", move));
  document.addEventListener("mouseup", () => document.removeEventListener("mousemove", move));
  mini.addEventListener("click", (ev) =>
    apply({ type: "minimap", x: ev.offsetX, y: ev.offsetY })
  );
  new win.ResizeObserver(() =>
    apply({ type: "resize", w: host.clientWidth, h: host.clientHeight })
  ).observe(host);
  document.addEventListener("dmt:viewer", (ev) => apply(ev.detail));
  document.addEventListener("dmt:export", () => {
    const link = document.createElement("a");
    link.href = `data:image/svg+xml;charset=utf-8,${win.encodeURIComponent(exportSvg(data, state))}`;
    link.download = "erd.svg";
    link.click();
  });
  win.requestAnimationFrame(render);
}
