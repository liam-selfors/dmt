"""Browser-side rendering half of the interactive ERD.

Returns the JavaScript source (``script``) and stylesheet (``stylesheet``)
that draw an ``ErdGraph`` at its precomputed ``Layout`` as SVG.
"""

import json

_CSS = """.dmt-viewer {
  position: relative;
  overflow: hidden;
  width: 100%;
  height: 100%;
  background: #fafafa;
  user-select: none;
  cursor: grab;
  font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
}
.dmt-viewer > svg.dmt-canvas {
  display: block;
  width: 100%;
  height: 100%;
}
.dmt-node {
  cursor: pointer;
  font-size: 12px;
  font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  transition: opacity 0.2s;
}
.dmt-node .dmt-node-box {
  fill: #ffffff;
  stroke: #607d8b;
  stroke-width: 1.5;
}
.dmt-node .dmt-node-header {
  stroke: none;
}
.dmt-node .dmt-node-name {
  font-weight: 600;
  fill: #263238;
}
.dmt-node .dmt-col {
  fill: #37474f;
}
.dmt-node .dmt-col-type {
  fill: #78909c;
}
.dmt-edge {
  transition: opacity 0.2s;
}
.dmt-edge path {
  fill: none;
  stroke: #78909c;
  stroke-width: 1.5;
}
.dmt-minimap {
  position: absolute;
  right: 12px;
  bottom: 12px;
  width: 200px;
  height: 150px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid #b0bec5;
  border-radius: 4px;
  cursor: pointer;
}
.dmt-minimap .dmt-minimap-node {
  fill: #b0bec5;
}
.dmt-minimap .dmt-minimap-view {
  fill: rgba(25, 118, 210, 0.12);
  stroke: #1976d2;
  stroke-width: 1;
}
.chg-added .dmt-node-box {
  stroke: #2e7d32;
  stroke-width: 2.5;
}
.chg-changed .dmt-node-box {
  stroke: #f9a825;
  stroke-width: 2.5;
}
.chg-dropped .dmt-node-box {
  stroke: #c62828;
  stroke-width: 2.5;
  stroke-dasharray: 6 4;
}
.dmt-dim {
  opacity: 0.15;
}
.dmt-highlight .dmt-node-box {
  stroke: #1976d2;
  stroke-width: 3;
}
"""

_JS = r"""(function () {
  "use strict";

  const CSS = __DMT_CSS__;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const MINI_W = 200;
  const MINI_H = 150;
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const SIDES = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };
  const CHANGE = { added: "chg-added", changed: "chg-changed", dropped: "chg-dropped" };

  function escapeXml(text) {
    return String(text).replace(/[&<>"']/g, (c) => ESC[c]);
  }

  function fitTransform(bounds, viewport, padding = 40) {
    const scale = Math.min(
      (viewport.w - 2 * padding) / bounds.w,
      (viewport.h - 2 * padding) / bounds.h,
      2
    );
    return {
      scale: scale,
      tx: (viewport.w - bounds.w * scale) / 2,
      ty: (viewport.h - bounds.h * scale) / 2,
    };
  }

  function crowFoot(x, y, side, cardinality, optional) {
    const dx = SIDES[side][0];
    const dy = SIDES[side][1];
    const px = -dy;
    const py = dx;
    let d;
    if (cardinality === "many") {
      const ax = x + dx * 12;
      const ay = y + dy * 12;
      d = `M ${ax} ${ay} L ${x + px * 6} ${y + py * 6} ` +
        `M ${ax} ${ay} L ${x} ${y} ` +
        `M ${ax} ${ay} L ${x - px * 6} ${y - py * 6}`;
    } else {
      const bx = x + dx * 8;
      const by = y + dy * 8;
      d = `M ${bx + px * 6} ${by + py * 6} L ${bx - px * 6} ${by - py * 6}`;
    }
    if (optional) {
      const cx = x + dx * 18;
      const cy = y + dy * 18;
      d += ` M ${cx - 4} ${cy} A 4 4 0 1 0 ${cx + 4} ${cy} A 4 4 0 1 0 ${cx - 4} ${cy}`;
    }
    return d;
  }

  function areaColor(name) {
    if (name == null) return "#ffffff";
    let sum = 0;
    for (let i = 0; i < name.length; i++) sum += name.charCodeAt(i);
    return `hsl(${(sum * 37) % 360}, 55%, 92%)`;
  }

  function changeClass(change) {
    return Object.prototype.hasOwnProperty.call(CHANGE, change) ? CHANGE[change] : "";
  }

  function shownColumns(columns, mode) {
    if (mode === "all") return columns;
    if (mode === "keys") return columns.filter((c) => c.pk || c.fk || c.unique);
    return [];
  }

  function nodeSvg(node, pos, columnMode) {
    const cc = changeClass(node.change);
    const cls = cc ? "dmt-node " + cc : "dmt-node";
    const x = pos.x;
    const y = pos.y;
    const w = pos.w;
    const h = pos.h;
    let out = `<g class="${escapeXml(cls)}" data-id="${escapeXml(node.id)}">` +
      `<rect class="${escapeXml("dmt-node-box")}" x="${escapeXml(x)}" y="${escapeXml(y)}" ` +
      `width="${escapeXml(w)}" height="${escapeXml(h)}" rx="${escapeXml(4)}"/>` +
      `<rect class="${escapeXml("dmt-node-header")}" x="${escapeXml(x)}" y="${escapeXml(y)}" ` +
      `width="${escapeXml(w)}" height="${escapeXml(28)}" fill="${escapeXml(areaColor(node.subject_area))}"/>` +
      `<text class="${escapeXml("dmt-node-name")}" x="${escapeXml(x + 8)}" y="${escapeXml(y + 19)}">` +
      `${escapeXml(node.name)}</text>`;
    shownColumns(node.columns, columnMode).forEach((c, i) => {
      const ry = y + 28 + 18 * i + 13;
      const glyph = c.pk ? "\u{1F511} " : c.fk ? "\u{1F517} " : "";
      out += `<text class="${escapeXml("dmt-col")}" x="${escapeXml(x + 8)}" y="${escapeXml(ry)}">` +
        `${escapeXml(glyph + c.name)}</text>` +
        `<text class="${escapeXml("dmt-col-type")}" x="${escapeXml(x + w - 8)}" y="${escapeXml(ry)}" ` +
        `text-anchor="${escapeXml("end")}">${escapeXml(c.type)}</text>`;
    });
    return out + "</g>";
  }

  function sideToward(p, q) {
    const dx = q[0] - p[0];
    const dy = q[1] - p[1];
    if (Math.abs(dx) >= Math.abs(dy)) return dx > 0 ? "right" : "left";
    return dy > 0 ? "bottom" : "top";
  }

  function edgeSvg(edge, route) {
    const d = route.map((p, i) => `${i ? "L" : "M"} ${p[0]} ${p[1]}`).join(" ");
    const s = route[0];
    const t = route[route.length - 1];
    const sourceCard = edge.cardinality === "one_to_one" ? "one" : "many";
    const sm = crowFoot(s[0], s[1], sideToward(s, route[1]), sourceCard, false);
    const tm = crowFoot(t[0], t[1], sideToward(t, route[route.length - 2]), "one", edge.optional);
    return `<g class="${escapeXml("dmt-edge")}" data-id="${escapeXml(edge.id)}">` +
      `<path class="${escapeXml("dmt-edge-line")}" d="${escapeXml(d)}"/>` +
      `<path class="${escapeXml("dmt-marker")}" d="${escapeXml(sm)}"/>` +
      `<path class="${escapeXml("dmt-marker")}" d="${escapeXml(tm)}"/>` +
      "</g>";
  }

  function routeBox(route) {
    const xs = route.map((p) => p[0]);
    const ys = route.map((p) => p[1]);
    const x = Math.min(...xs);
    const y = Math.min(...ys);
    return { x: x, y: y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  }

  function createViewer(container, graph, layout, options) {
    let current = layout;
    let t = { scale: 1, tx: 0, ty: 0 };
    let visible = null;
    let highlighted = new Set();
    let frame = 0;
    let drag = null;
    let suppressClick = false;
    const listeners = { select: [], transform: [] };

    container.classList.add("dmt-viewer");
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "dmt-canvas");
    const scene = document.createElementNS(SVG_NS, "g");
    const edgeLayer = document.createElementNS(SVG_NS, "g");
    const nodeLayer = document.createElementNS(SVG_NS, "g");
    scene.appendChild(edgeLayer);
    scene.appendChild(nodeLayer);
    svg.appendChild(scene);
    container.appendChild(svg);

    const mini = document.createElementNS(SVG_NS, "svg");
    mini.setAttribute("class", "dmt-minimap");
    mini.setAttribute("width", String(MINI_W));
    mini.setAttribute("height", String(MINI_H));
    const miniNodes = document.createElementNS(SVG_NS, "g");
    const miniView = document.createElementNS(SVG_NS, "rect");
    miniView.setAttribute("class", "dmt-minimap-view");
    mini.appendChild(miniNodes);
    mini.appendChild(miniView);
    container.appendChild(mini);

    function emit(event, value) {
      listeners[event].forEach((fn) => fn(value));
    }

    function viewport() {
      return { w: container.clientWidth, h: container.clientHeight };
    }

    function shown(id) {
      return visible === null || visible.has(id);
    }

    function getTransform() {
      return { scale: t.scale, tx: t.tx, ty: t.ty };
    }

    function schedule() {
      if (!frame) frame = requestAnimationFrame(draw);
    }

    function setT(next) {
      t = next;
      emit("transform", getTransform());
      schedule();
    }

    function applyHighlight() {
      const any = highlighted.size > 0;
      nodeLayer.querySelectorAll(".dmt-node").forEach((el) => {
        const on = highlighted.has(el.getAttribute("data-id"));
        el.classList.toggle("dmt-highlight", any && on);
        el.classList.toggle("dmt-dim", any && !on);
      });
    }

    function miniScale() {
      return Math.min(MINI_W / Math.max(current.width, 1), MINI_H / Math.max(current.height, 1));
    }

    function drawMiniNodes() {
      const s = miniScale();
      let html = "";
      for (const n of graph.nodes) {
        if (!shown(n.id)) continue;
        const p = current.positions[n.id];
        html += `<rect class="dmt-minimap-node" x="${p.x * s}" y="${p.y * s}" ` +
          `width="${p.w * s}" height="${p.h * s}"/>`;
      }
      miniNodes.innerHTML = html;
    }

    function drawMiniView(vp) {
      const s = miniScale();
      miniView.setAttribute("x", String((-t.tx / t.scale) * s));
      miniView.setAttribute("y", String((-t.ty / t.scale) * s));
      miniView.setAttribute("width", String((vp.w / t.scale) * s));
      miniView.setAttribute("height", String((vp.h / t.scale) * s));
    }

    function draw() {
      frame = 0;
      scene.setAttribute("transform", `translate(${t.tx} ${t.ty}) scale(${t.scale})`);
      const vp = viewport();
      const x0 = -t.tx / t.scale;
      const y0 = -t.ty / t.scale;
      const x1 = (vp.w - t.tx) / t.scale;
      const y1 = (vp.h - t.ty) / t.scale;
      const within = (b) => b.x + b.w >= x0 && b.x <= x1 && b.y + b.h >= y0 && b.y <= y1;
      let nodesHtml = "";
      for (const n of graph.nodes) {
        if (!shown(n.id)) continue;
        const p = current.positions[n.id];
        if (within(p)) nodesHtml += nodeSvg(n, p, current.column_mode);
      }
      let edgesHtml = "";
      for (const e of graph.edges) {
        if (!shown(e.source) || !shown(e.target)) continue;
        const r = current.routes[e.id];
        if (within(routeBox(r))) edgesHtml += edgeSvg(e, r);
      }
      edgeLayer.innerHTML = edgesHtml;
      nodeLayer.innerHTML = nodesHtml;
      applyHighlight();
      drawMiniView(vp);
    }

    function fit() {
      setT(fitTransform({ w: current.width, h: current.height }, viewport()));
    }

    function zoom(factor, cx, cy) {
      setT({
        scale: t.scale * factor,
        tx: cx - (cx - t.tx) * factor,
        ty: cy - (cy - t.ty) * factor,
      });
    }

    function panBy(dx, dy) {
      setT({ scale: t.scale, tx: t.tx + dx, ty: t.ty + dy });
    }

    function centerOn(x, y) {
      const vp = viewport();
      setT({ scale: t.scale, tx: vp.w / 2 - x * t.scale, ty: vp.h / 2 - y * t.scale });
    }

    function center(id) {
      const p = current.positions[id];
      centerOn(p.x + p.w / 2, p.y + p.h / 2);
    }

    function highlight(ids) {
      highlighted = new Set(ids);
      applyHighlight();
    }

    function setVisible(ids) {
      visible = ids === null ? null : new Set(ids);
      drawMiniNodes();
      schedule();
    }

    function setLayout(next) {
      current = next;
      drawMiniNodes();
      schedule();
    }

    function exportSvg() {
      let nodes = "";
      for (const n of graph.nodes) {
        if (shown(n.id)) nodes += nodeSvg(n, current.positions[n.id], current.column_mode);
      }
      let edges = "";
      for (const e of graph.edges) {
        if (shown(e.source) && shown(e.target)) edges += edgeSvg(e, current.routes[e.id]);
      }
      return `<svg xmlns="${SVG_NS}" width="${current.width}" height="${current.height}" ` +
        `viewBox="0 0 ${current.width} ${current.height}">` +
        `<style>${escapeXml(CSS)}</style>${edges}${nodes}</svg>`;
    }

    function on(event, fn) {
      listeners[event].push(fn);
    }

    svg.addEventListener("mousedown", (ev) => {
      drag = { x: ev.clientX, y: ev.clientY, sx: ev.clientX, sy: ev.clientY };
      suppressClick = false;
    });
    window.addEventListener("mousemove", (ev) => {
      if (!drag) return;
      const dx = ev.clientX - drag.x;
      const dy = ev.clientY - drag.y;
      drag.x = ev.clientX;
      drag.y = ev.clientY;
      if (Math.abs(ev.clientX - drag.sx) + Math.abs(ev.clientY - drag.sy) > 3) suppressClick = true;
      panBy(dx, dy);
    });
    window.addEventListener("mouseup", () => {
      drag = null;
    });
    svg.addEventListener("click", (ev) => {
      if (suppressClick) return;
      const g = ev.target.closest(".dmt-node");
      if (g) emit("select", g.getAttribute("data-id"));
    });
    svg.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      zoom(Math.exp(-ev.deltaY * 0.0015), ev.clientX - r.left, ev.clientY - r.top);
    }, { passive: false });
    mini.addEventListener("click", (ev) => {
      const r = mini.getBoundingClientRect();
      const s = miniScale();
      centerOn((ev.clientX - r.left) / s, (ev.clientY - r.top) / s);
    });

    drawMiniNodes();
    fit();

    return {
      fit: fit,
      zoom: zoom,
      panBy: panBy,
      center: center,
      highlight: highlight,
      setVisible: setVisible,
      setLayout: setLayout,
      getTransform: getTransform,
      exportSvg: exportSvg,
      on: on,
    };
  }

  const DMT = globalThis.DMT || (globalThis.DMT = {});
  DMT.render = {
    fitTransform: fitTransform,
    crowFoot: crowFoot,
    areaColor: areaColor,
    changeClass: changeClass,
    escapeXml: escapeXml,
    nodeSvg: nodeSvg,
    edgeSvg: edgeSvg,
  };
  DMT.createViewer = createViewer;
})();
"""


def script():
    """Return the viewer JavaScript source."""
    return _JS.replace("__DMT_CSS__", json.dumps(_CSS))


def stylesheet():
    """Return the viewer CSS."""
    return _CSS
