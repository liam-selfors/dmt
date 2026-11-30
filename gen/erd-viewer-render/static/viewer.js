// ERD viewer rendering: pure functions over JSON plus init(document) wiring.

export function fitTransform(bounds, viewport, padding = 40) {
  const bx = bounds.x ?? 0;
  const by = bounds.y ?? 0;
  const bw = bounds.w === 0 ? 1 : bounds.w;
  const bh = bounds.h === 0 ? 1 : bounds.h;
  const scale = Math.min((viewport.w - 2 * padding) / bw, (viewport.h - 2 * padding) / bh, 2);
  return {
    scale: scale,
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
  const s = transform.scale;
  const W = layout.width === 0 ? 1 : layout.width;
  const H = layout.height === 0 ? 1 : layout.height;
  const vx = -transform.tx / s;
  const vy = -transform.ty / s;
  const uw = viewport.w / s;
  const uh = viewport.h / s;
  const x0 = Math.min(0, vx);
  const y0 = Math.min(0, vy);
  const rw = Math.max(W, vx + uw) - x0;
  const rh = Math.max(H, vy + uh) - y0;
  const bw = rw === 0 ? 1 : rw;
  const bh = rh === 0 ? 1 : rh;
  const k = Math.min(160 / bw, 120 / bh);
  const ox = (160 - bw * k) / 2 - x0 * k;
  const oy = (120 - bh * k) / 2 - y0 * k;
  return { k: k, ox: ox, oy: oy, x: vx * k + ox, y: vy * k + oy, w: uw * k, h: uh * k };
}

export function crowFoot(x, y, side, cardinality, optional) {
  const units = { right: [1, 0], left: [-1, 0], bottom: [0, 1], top: [0, -1] };
  const ux = units[side][0];
  const uy = units[side][1];
  let d;
  if (cardinality === "many") {
    const tx = x + 12 * ux;
    const ty = y + 12 * uy;
    d = "M " + String(tx) + " " + String(ty) + " L " + String(x - 6 * uy) + " " + String(y - 6 * ux) +
      " M " + String(tx) + " " + String(ty) + " L " + String(x) + " " + String(y) +
      " M " + String(tx) + " " + String(ty) + " L " + String(x + 6 * uy) + " " + String(y + 6 * ux);
  } else {
    const mx = x + 8 * ux;
    const my = y + 8 * uy;
    d = "M " + String(mx - 6 * uy) + " " + String(my - 6 * ux) + " L " + String(mx + 6 * uy) + " " + String(my + 6 * ux);
  }
  if (optional) {
    const cx = x + 20 * ux;
    const cy = y + 20 * uy;
    d = d + " M " + String(cx + 4) + " " + String(cy) + " A 4 4 0 1 0 " + String(cx - 4) + " " + String(cy) +
      " A 4 4 0 1 0 " + String(cx + 4) + " " + String(cy);
  }
  return d;
}

export function areaColor(name) {
  if (name == null) {
    return "#ffffff";
  }
  const text = String(name);
  let sum = 0;
  for (let i = 0; i < text.length; i++) {
    sum += text.charCodeAt(i);
  }
  return "hsl(" + String((sum * 37) % 360) + ", 55%, 92%)";
}

export function changeClass(change) {
  const classes = { added: "chg-added", changed: "chg-changed", dropped: "chg-dropped" };
  return Object.prototype.hasOwnProperty.call(classes, change) ? classes[change] : "";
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
  const klass = ["dmt-node", changeClass(node.change), cls].filter((c) => c).join(" ");
  const shown = {
    all: () => true,
    keys: (c) => c.pk || c.fk || c.unique,
    none: () => false,
  }[columnMode];
  const cols = node.columns.filter((c) => shown(c));
  let out = "<g class=\"" + escapeXml(klass) + "\" data-id=\"" + escapeXml(node.id) +
    "\" transform=\"translate(" + escapeXml(pos.x) + " " + escapeXml(pos.y) + ")\">" +
    "<rect width=\"" + escapeXml(pos.w) + "\" height=\"" + escapeXml(pos.h) +
    "\" fill=\"" + escapeXml(areaColor(node.subject_area)) + "\"/>" +
    "<text class=\"dmt-title\" x=\"8\" y=\"20\">" + escapeXml(node.name) + "</text>";
  cols.forEach((c, i) => {
    const glyph = c.pk ? "🔑 " : (c.fk ? "🔗 " : "");
    out += "<text class=\"dmt-col\" x=\"8\" y=\"" + escapeXml(42 + 18 * i) + "\">" +
      escapeXml(glyph + c.name + " " + c.type) + "</text>";
  });
  return out + "</g>";
}

export function edgeSvg(edge, route) {
  const sideToward = (p, q) => {
    if (q[0] > p[0]) {
      return "right";
    }
    if (q[0] < p[0]) {
      return "left";
    }
    return q[1] > p[1] ? "bottom" : "top";
  };
  const klass = ["dmt-edge", changeClass(edge.change)].filter((c) => c).join(" ");
  const d = "M " + route.map((p) => String(p[0]) + " " + String(p[1])).join(" L ");
  const p0 = route[0];
  const p1 = route[1];
  const pn = route[route.length - 1];
  const pm = route[route.length - 2];
  const source = crowFoot(p0[0], p0[1], sideToward(p0, p1),
    edge.cardinality === "one_to_one" ? "one" : "many", false);
  const target = crowFoot(pn[0], pn[1], sideToward(pn, pm), "one", edge.optional);
  return "<g class=\"" + escapeXml(klass) + "\" data-id=\"" + escapeXml(edge.id) + "\">" +
    "<path d=\"" + escapeXml(d) + "\"/>" +
    "<path class=\"dmt-marker\" d=\"" + escapeXml(source) + "\"/>" +
    "<path class=\"dmt-marker\" d=\"" + escapeXml(target) + "\"/></g>";
}

export function sceneSvg(data, state) {
  const L = data.layouts[state.mode];
  const t = state.transform;
  const inView = new Set(visibleIds(L, t, state.viewport));
  const drawn = new Set(data.graph.nodes.map((n) => n.id).filter((id) =>
    inView.has(id) && (state.visible === null || state.visible.includes(id))));
  const highlighted = new Set(state.highlight);
  const clsOf = (id) => {
    if (highlighted.size === 0) {
      return "";
    }
    return highlighted.has(id) ? "dmt-highlight" : "dmt-dim";
  };
  const edges = data.graph.edges
    .filter((e) => drawn.has(e.source) && drawn.has(e.target))
    .map((e) => edgeSvg(e, L.routes[e.id]))
    .join("");
  const nodes = data.graph.nodes
    .filter((n) => drawn.has(n.id))
    .map((n) => nodeSvg(n, L.positions[n.id], state.mode, clsOf(n.id)))
    .join("");
  return "<svg class=\"dmt-viewer\" width=\"" + escapeXml(state.viewport.w) + "\" height=\"" +
    escapeXml(state.viewport.h) + "\"><g transform=\"translate(" + escapeXml(t.tx) + " " +
    escapeXml(t.ty) + ") scale(" + escapeXml(t.scale) + ")\">" + edges + nodes + "</g></svg>";
}

export function minimapSvg(data, state) {
  const L = data.layouts[state.mode];
  const r = minimapRect(L, state.transform, state.viewport);
  const rects = data.graph.nodes.map((n) => {
    const p = L.positions[n.id];
    return "<rect x=\"" + escapeXml(p.x * r.k + r.ox) + "\" y=\"" + escapeXml(p.y * r.k + r.oy) +
      "\" width=\"" + escapeXml(p.w * r.k) + "\" height=\"" + escapeXml(p.h * r.k) + "\"/>";
  }).join("");
  return "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\">" + rects +
    "<rect class=\"dmt-minimap-view\" x=\"" + escapeXml(r.x) + "\" y=\"" + escapeXml(r.y) +
    "\" width=\"" + escapeXml(r.w) + "\" height=\"" + escapeXml(r.h) + "\"/></svg>";
}

export function exportSvg(data, state) {
  const L = data.layouts[state.mode];
  const W = L.width + 40;
  const H = L.height + 40;
  const drawn = new Set(data.graph.nodes.map((n) => n.id).filter((id) =>
    state.visible === null || state.visible.includes(id)));
  const edges = data.graph.edges
    .filter((e) => drawn.has(e.source) && drawn.has(e.target))
    .map((e) => edgeSvg(e, L.routes[e.id]))
    .join("");
  const nodes = data.graph.nodes
    .filter((n) => drawn.has(n.id))
    .map((n) => nodeSvg(n, L.positions[n.id], state.mode))
    .join("");
  return "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" + escapeXml(W) + "\" height=\"" +
    escapeXml(H) + "\" viewBox=\"0 0 " + escapeXml(W) + " " + escapeXml(H) + "\">" +
    "<style>.dmt-node rect{stroke:#334e68}.dmt-edge path{fill:none;stroke:#627d98}text{font:12px sans-serif}</style>" +
    "<g transform=\"translate(20 20)\">" + edges + nodes + "</g></svg>";
}

export function pointerOffset(clientX, clientY, rect) {
  return { x: clientX - rect.left, y: clientY - rect.top };
}

export function initialState(data, viewport) {
  const L = data.layouts.keys;
  return {
    mode: "keys",
    transform: fitTransform({ w: L.width, h: L.height }, viewport, 40),
    viewport: { w: viewport.w, h: viewport.h },
    highlight: [],
    visible: null,
    fitted: true,
  };
}

export function reduce(state, event, data) {
  const next = JSON.parse(JSON.stringify(state));
  const t = next.transform;
  const s = t.scale;
  const vw = next.viewport.w;
  const vh = next.viewport.h;
  switch (event.type) {
    case "resize": {
      const L = data.layouts[next.mode];
      next.viewport = { w: event.w, h: event.h };
      if (next.fitted) {
        next.transform = fitTransform({ w: L.width, h: L.height }, next.viewport, 40);
      }
      return next;
    }
    case "fit": {
      const L = data.layouts[next.mode];
      const ids = (event.ids ?? []).filter((id) => Object.prototype.hasOwnProperty.call(L.positions, id));
      if (ids.length === 0) {
        next.transform = fitTransform({ w: L.width, h: L.height }, next.viewport, 40);
        next.fitted = true;
        return next;
      }
      const ps = ids.map((id) => L.positions[id]);
      const x0 = Math.min(...ps.map((p) => p.x));
      const y0 = Math.min(...ps.map((p) => p.y));
      const x1 = Math.max(...ps.map((p) => p.x + p.w));
      const y1 = Math.max(...ps.map((p) => p.y + p.h));
      next.transform = fitTransform({ x: x0, y: y0, w: x1 - x0, h: y1 - y0 }, next.viewport, 40);
      next.fitted = false;
      return next;
    }
    case "wheel": {
      const f = event.deltaY < 0 ? 1.1 : 1 / 1.1;
      const s2 = Math.min(4, Math.max(0.05, s * f));
      next.transform = {
        scale: s2,
        tx: event.x - (event.x - t.tx) * s2 / s,
        ty: event.y - (event.y - t.ty) * s2 / s,
      };
      next.fitted = false;
      return next;
    }
    case "drag":
      next.transform = { scale: s, tx: t.tx + event.dx, ty: t.ty + event.dy };
      next.fitted = false;
      return next;
    case "center": {
      const L = data.layouts[next.mode];
      if (!Object.prototype.hasOwnProperty.call(L.positions, event.id)) {
        return next;
      }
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
      const L = data.layouts[next.mode];
      const r = minimapRect(L, t, next.viewport);
      next.transform = {
        scale: s,
        tx: vw / 2 - ((event.x - r.ox) / r.k) * s,
        ty: vh / 2 - ((event.y - r.oy) / r.k) * s,
      };
      next.fitted = false;
      return next;
    }
    case "highlight":
      next.highlight = [...new Set(event.ids)].sort();
      return next;
    case "visible":
      next.visible = event.ids === null ? null : [...new Set(event.ids)].sort();
      return next;
    case "columnMode": {
      if (!["keys", "all", "none"].includes(event.mode)) {
        return next;
      }
      next.mode = event.mode;
      if (next.fitted) {
        const L = data.layouts[event.mode];
        next.transform = fitTransform({ w: L.width, h: L.height }, next.viewport, 40);
      }
      return next;
    }
    default:
      return next;
  }
}

export function init(document) {
  const win = document.defaultView;
  const data = JSON.parse(document.querySelector("#dmt-data").textContent);
  const host = document.querySelector("#dmt-erd");
  host.classList.add("dmt-viewer-host");
  const scene = document.createElement("div");
  scene.className = "dmt-scene";
  const minimap = document.createElement("div");
  minimap.className = "dmt-minimap-host";
  host.append(scene, minimap);
  const box = scene.getBoundingClientRect();
  const size = pointerOffset(box.right, box.bottom, box);
  let state = initialState(data, { w: size.x, h: size.y });
  let frame;
  const render = () => {
    scene.innerHTML = sceneSvg(data, state);
    minimap.innerHTML = minimapSvg(data, state);
    scene.querySelectorAll(".dmt-node").forEach((node) => node.addEventListener("click", (ev) =>
      document.dispatchEvent(new win.CustomEvent("dmt:select", {
        detail: { id: node.getAttribute("data-id"), shift: ev.shiftKey },
      }))));
  };
  const dispatch = (event) => {
    state = reduce(state, event, data);
    win.cancelAnimationFrame(frame);
    frame = win.requestAnimationFrame(render);
  };
  render();
  scene.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const at = pointerOffset(ev.clientX, ev.clientY, scene.getBoundingClientRect());
    dispatch({ type: "wheel", deltaY: ev.deltaY, x: at.x, y: at.y });
  }, { passive: false });
  const move = (ev) => dispatch({ type: "drag", dx: ev.movementX, dy: ev.movementY });
  scene.addEventListener("mousedown", (ev) => {
    ev.preventDefault();
    document.addEventListener("mousemove", move);
  });
  document.addEventListener("mouseup", () => document.removeEventListener("mousemove", move));
  minimap.addEventListener("click", (ev) => {
    const at = pointerOffset(ev.clientX, ev.clientY, minimap.getBoundingClientRect());
    dispatch({ type: "minimap", x: at.x, y: at.y });
  });
  new win.ResizeObserver((entries) => entries.forEach((entry) =>
    dispatch({ type: "resize", w: entry.contentRect.width, h: entry.contentRect.height }))).observe(scene);
  document.addEventListener("dmt:viewer", (ev) => dispatch(ev.detail));
  document.addEventListener("dmt:export", () => {
    const link = document.createElement("a");
    link.href = win.URL.createObjectURL(new win.Blob([exportSvg(data, state)], { type: "image/svg+xml" }));
    link.download = "erd.svg";
    link.click();
  });
}
