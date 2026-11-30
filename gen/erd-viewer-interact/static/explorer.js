// ERD explorer: search, focus, paths, filters, details and URL state.
// Every decision is a pure export; init(document) only applies effects.

function esc(text) {
  return String(text)
    .replace(new RegExp("&", "g"), "&amp;")
    .replace(new RegExp("<", "g"), "&lt;")
    .replace(new RegExp(">", "g"), "&gt;")
    .replace(new RegExp("\"", "g"), "&quot;")
    .replace(new RegExp("'", "g"), "&#39;");
}

function cmp(a, b) {
  if (a < b) {
    return -1;
  }
  if (a > b) {
    return 1;
  }
  return 0;
}

function nodeMap(graph) {
  const map = new Map();
  for (const node of graph.nodes) {
    map.set(node.id, node);
  }
  return map;
}

function adjacency(graph) {
  const sets = new Map();
  function link(x, y) {
    if (!sets.has(x)) {
      sets.set(x, new Set());
    }
    sets.get(x).add(y);
  }
  for (const edge of graph.edges) {
    link(edge.source, edge.target);
    link(edge.target, edge.source);
  }
  const adj = new Map();
  for (const [id, set] of sets) {
    adj.set(id, Array.from(set).sort(cmp));
  }
  return adj;
}

export function search(graph, text, limit) {
  const max = limit === undefined ? 20 : limit;
  const q = String(text).trim().toLowerCase();
  if (q === "") {
    return [];
  }
  const found = [];
  for (const node of graph.nodes) {
    const name = String(node.name).toLowerCase();
    let hit = null;
    if (name === q) {
      hit = { id: node.id, score: 100, match: "name", column: null };
    } else if (name.startsWith(q)) {
      hit = { id: node.id, score: 80, match: "name", column: null };
    } else if (name.includes(q)) {
      hit = { id: node.id, score: 60, match: "name", column: null };
    } else {
      const col = node.columns.find(function (c) {
        return String(c.name).toLowerCase().includes(q);
      });
      if (col !== undefined) {
        hit = { id: node.id, score: 40, match: "column", column: col.name };
      } else if (String(node.description).toLowerCase().includes(q)) {
        hit = { id: node.id, score: 20, match: "description", column: null };
      }
    }
    if (hit !== null) {
      found.push({ hit: hit, name: node.name });
    }
  }
  found.sort(function (a, b) {
    return b.hit.score - a.hit.score || cmp(a.name, b.name);
  });
  return found.slice(0, max).map(function (f) {
    return f.hit;
  });
}

export function neighborhood(graph, ids, hops) {
  const adj = adjacency(graph);
  const seen = new Set(ids);
  let frontier = Array.from(seen);
  for (let i = 0; i < hops; i += 1) {
    const next = [];
    for (const id of frontier) {
      for (const n of adj.get(id) || []) {
        if (!seen.has(n)) {
          seen.add(n);
          next.push(n);
        }
      }
    }
    frontier = next;
  }
  return Array.from(seen).sort(cmp);
}

export function shortestPath(graph, a, b) {
  if (a === b) {
    return [a];
  }
  const adj = adjacency(graph);
  const prev = new Map([[a, null]]);
  const queue = [a];
  for (let i = 0; i < queue.length; i += 1) {
    const cur = queue[i];
    for (const n of adj.get(cur) || []) {
      if (!prev.has(n)) {
        prev.set(n, cur);
        if (n === b) {
          const path = [b];
          let c = cur;
          while (c !== null) {
            path.unshift(c);
            c = prev.get(c);
          }
          return path;
        }
        queue.push(n);
      }
    }
  }
  return [];
}

export function applyFilters(graph, f) {
  const schemas = f.schemas || [];
  const tags = f.tags || [];
  const areas = f.subjectAreas || [];
  const packages = f.packages || [];
  const ids = [];
  for (const node of graph.nodes) {
    if (schemas.length > 0 && !schemas.includes(node.schema)) {
      continue;
    }
    if (tags.length > 0 && !node.tags.some(function (t) { return tags.includes(t); })) {
      continue;
    }
    if (areas.length > 0 && !areas.includes(node.subject_area)) {
      continue;
    }
    if (packages.length > 0 && !packages.includes(node.package)) {
      continue;
    }
    if (f.changedOnly === true && node.change === null) {
      continue;
    }
    ids.push(node.id);
  }
  return ids.sort(cmp);
}

export function filtersFrom(pairs) {
  const lists = { schemas: [], tags: [], subjectAreas: [], packages: [] };
  let changedOnly = false;
  for (const [key, value] of pairs) {
    if (key === "changedOnly") {
      changedOnly = true;
    } else if (Object.prototype.hasOwnProperty.call(lists, key)) {
      lists[key].push(value);
    }
  }
  return {
    schemas: lists.schemas,
    tags: lists.tags,
    subjectAreas: lists.subjectAreas,
    packages: lists.packages,
    changedOnly: changedOnly,
  };
}

export function detailHtml(node, graph) {
  const nodes = nodeMap(graph);
  let html = "<h2>" + esc(node.name) + "</h2><p class=\"dmt-sub\">" +
    esc(node.schema) + " · " + esc(node.package) + "</p>";
  if (node.description) {
    html += "<p>" + esc(node.description) + "</p>";
  }
  html += "<table class=\"dmt-cols\"><tr><th>column</th><th>type</th>" +
    "<th>nullable</th><th>keys</th><th>classification</th></tr>";
  for (const col of node.columns) {
    const keys = [];
    if (col.pk) {
      keys.push("PK");
    }
    if (col.fk) {
      keys.push("FK");
    }
    if (col.unique) {
      keys.push("UK");
    }
    html += "<tr><td>" + esc(col.name) + "</td><td>" + esc(col.type) +
      "</td><td>" + (col.nullable ? "yes" : "no") + "</td><td>" +
      esc(keys.join(" ")) + "</td><td>" +
      esc(col.classification === null ? "" : col.classification) + "</td></tr>";
  }
  html += "</table>";
  const out = graph.edges.filter(function (e) { return e.source === node.id; });
  if (out.length > 0) {
    html += "<h3>References</h3><ul>";
    for (const e of out) {
      html += "<li>" + esc(e.name) + " → " + esc(nodes.get(e.target).name) +
        " (" + esc(e.mode === null ? "-" : e.mode) + ")</li>";
    }
    html += "</ul>";
  }
  const inc = graph.edges.filter(function (e) { return e.target === node.id; });
  if (inc.length > 0) {
    html += "<h3>Referenced by</h3><ul>";
    for (const e of inc) {
      html += "<li>" + esc(e.name) + " ← " + esc(nodes.get(e.source).name) +
        " (" + esc(e.mode === null ? "-" : e.mode) + ")</li>";
    }
    html += "</ul>";
  }
  if (node.dbt.models.length > 0) {
    html += "<h3>dbt</h3><ul>";
    for (const m of node.dbt.models) {
      html += "<li>" + esc(m) + "</li>";
    }
    html += "</ul>";
  }
  return html;
}

export function resultsHtml(hits, graph) {
  const nodes = nodeMap(graph);
  return hits.map(function (hit) {
    const small = hit.column === null ? "" : " <small>" + esc(hit.column) + "</small>";
    return "<li class=\"dmt-result\" data-id=\"" + esc(hit.id) + "\">" +
      esc(nodes.get(hit.id).name) + small + "</li>";
  }).join("");
}

export function parseHash(hash) {
  const out = {};
  const body = String(hash).replace(new RegExp("^#"), "");
  for (const part of body.split("&")) {
    const at = part.indexOf("=");
    if (at < 0) {
      continue;
    }
    const key = part.slice(0, at);
    const raw = part.slice(at + 1);
    if (key === "focus" || key === "q") {
      out[key] = decodeURIComponent(raw);
    } else if (key === "hops") {
      out.hops = Number(decodeURIComponent(raw));
    } else if (key === "path") {
      out.path = raw.split(",").map(function (p) { return decodeURIComponent(p); });
    }
  }
  return out;
}

export function formatHash(state) {
  const parts = [];
  for (const key of ["focus", "hops", "q", "path"]) {
    const v = state[key];
    if (v === undefined || v === null || v === "") {
      continue;
    }
    if (Array.isArray(v)) {
      if (v.length === 0) {
        continue;
      }
      parts.push(key + "=" + v.map(function (x) { return encodeURIComponent(x); }).join(","));
    } else {
      parts.push(key + "=" + encodeURIComponent(String(v)));
    }
  }
  return parts.length === 0 ? "" : "#" + parts.join("&");
}

export function initialState() {
  return { focus: null, hops: 1, q: "", path: [], selected: null };
}

function copy(state) {
  return Object.assign({}, state, { path: state.path.slice() });
}

function hashEffect(state) {
  const value = formatHash({
    focus: state.focus,
    hops: state.focus === null ? null : state.hops,
    q: state.q,
    path: state.path,
  });
  return { type: "hash", value: value === "" ? "#" : value };
}

function focusEffects(graph, node, hops) {
  const ids = neighborhood(graph, [node.id], hops);
  return [
    { type: "viewer", event: { type: "highlight", ids: ids } },
    { type: "viewer", event: { type: "fit", ids: ids.slice() } },
    { type: "detail", html: detailHtml(node, graph) },
  ];
}

export function reduce(state, event, graph) {
  const nodes = nodeMap(graph);
  const same = { state: copy(state), effects: [] };
  if (event.type === "load") {
    const p = parseHash(event.hash);
    const focus = nodes.has(p.focus) ? p.focus : null;
    const next = Object.assign({}, state, {
      focus: focus,
      hops: p.hops === undefined ? 1 : p.hops,
      q: p.q === undefined ? "" : p.q,
      path: (p.path === undefined ? [] : p.path).filter(function (id) { return nodes.has(id); }),
      selected: focus,
    });
    let effects = [];
    if (next.q) {
      effects.push({ type: "searchText", text: next.q });
      effects.push({ type: "results", html: resultsHtml(search(graph, next.q), graph) });
    }
    if (focus !== null) {
      effects = effects.concat(focusEffects(graph, nodes.get(focus), next.hops));
    }
    if (next.path.length > 0) {
      effects.push({ type: "viewer", event: { type: "highlight", ids: next.path.slice() } });
    }
    return { state: next, effects: effects };
  }
  if (event.type === "search") {
    const next = Object.assign(copy(state), { q: event.text });
    return {
      state: next,
      effects: [
        { type: "results", html: resultsHtml(search(graph, event.text), graph) },
        hashEffect(next),
      ],
    };
  }
  if (event.type === "choose") {
    if (!nodes.has(event.id)) {
      return same;
    }
    const next = Object.assign({}, state, { focus: event.id, selected: event.id, path: [] });
    return {
      state: next,
      effects: focusEffects(graph, nodes.get(event.id), next.hops).concat([hashEffect(next)]),
    };
  }
  if (event.type === "select") {
    if (!nodes.has(event.id)) {
      return same;
    }
    if (event.shift && state.selected !== null && state.selected !== event.id) {
      const path = shortestPath(graph, state.selected, event.id);
      const next = Object.assign({}, state, { path: path });
      return {
        state: next,
        effects: [
          { type: "viewer", event: { type: "highlight", ids: path.slice() } },
          hashEffect(next),
        ],
      };
    }
    const next = Object.assign(copy(state), { selected: event.id });
    return {
      state: next,
      effects: [{ type: "detail", html: detailHtml(nodes.get(event.id), graph) }],
    };
  }
  if (event.type === "key") {
    if (event.key === "Escape") {
      const next = Object.assign({}, state, { focus: null, selected: null, q: "", path: [] });
      return {
        state: next,
        effects: [
          { type: "viewer", event: { type: "highlight", ids: [] } },
          { type: "searchText", text: "" },
          { type: "results", html: "" },
          hashEffect(next),
        ],
      };
    }
    if (["INPUT", "TEXTAREA", "SELECT"].includes(event.tag)) {
      return same;
    }
    if (event.key === "/") {
      return { state: copy(state), effects: [{ type: "focusSearch" }] };
    }
    if (event.key === "f") {
      return { state: copy(state), effects: [{ type: "viewer", event: { type: "fit" } }] };
    }
    return same;
  }
  if (event.type === "filters") {
    const f = event.filters;
    const empty = ["schemas", "tags", "subjectAreas", "packages"].every(function (k) {
      return (f[k] || []).length === 0;
    });
    const ids = empty && f.changedOnly !== true ? null : applyFilters(graph, f);
    return { state: copy(state), effects: [{ type: "viewer", event: { type: "visible", ids: ids } }] };
  }
  if (event.type === "columnMode") {
    return {
      state: copy(state),
      effects: [{ type: "viewer", event: { type: "columnMode", mode: event.mode } }],
    };
  }
  return same;
}

export function init(document) {
  const graph = JSON.parse(document.querySelector("#dmt-data").textContent).graph;
  const searchBox = document.querySelector("#dmt-search");
  const filterBox = document.querySelector("#dmt-filters");
  const modeBox = document.querySelector("#dmt-column-mode");
  let state = initialState();
  function feed(event) {
    const out = reduce(state, event, graph);
    state = out.state;
    out.effects.forEach(function (effect) {
      apply[effect.type](effect);
    });
  }
  function wireResults() {
    document.querySelectorAll(".dmt-result").forEach(function (el) {
      el.addEventListener("click", function () {
        feed({ type: "choose", id: el.getAttribute("data-id") });
      });
    });
  }
  const apply = {
    viewer: function (effect) {
      document.dispatchEvent(new CustomEvent("dmt:viewer", { detail: effect.event }));
    },
    detail: function (effect) {
      document.querySelector("#dmt-detail").innerHTML = effect.html;
    },
    results: function (effect) {
      document.querySelector("#dmt-results").innerHTML = effect.html;
      wireResults();
    },
    searchText: function (effect) {
      searchBox.value = effect.text;
    },
    hash: function (effect) {
      history.replaceState(null, "", effect.value);
    },
    focusSearch: function () {
      searchBox.focus();
    },
  };
  searchBox.addEventListener("input", function () {
    feed({ type: "search", text: searchBox.value });
  });
  document.addEventListener("dmt:select", function (ev) {
    feed({ type: "select", id: ev.detail.id, shift: ev.detail.shift });
  });
  document.addEventListener("keydown", function (ev) {
    feed({ type: "key", key: ev.key, tag: ev.target.tagName });
  });
  filterBox.addEventListener("change", function () {
    const pairs = Array.from(filterBox.querySelectorAll("input:checked")).map(function (box) {
      return [box.getAttribute("data-filter"), box.value];
    });
    feed({ type: "filters", filters: filtersFrom(pairs) });
  });
  modeBox.addEventListener("change", function () {
    feed({ type: "columnMode", mode: modeBox.value });
  });
  feed({ type: "load", hash: location.hash });
}
