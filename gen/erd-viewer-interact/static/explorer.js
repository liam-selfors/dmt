// ERD explorer: search, focus, paths, filters, detail panel, keys, URL state.
// Every decision is a pure export; init(document) only applies effects.

const ESCAPES = [
  ["&", "&amp;"],
  ["<", "&lt;"],
  [">", "&gt;"],
  ['"', "&quot;"],
  ["'", "&#39;"],
];

function esc(text) {
  return ESCAPES.reduce((s, pair) => s.split(pair[0]).join(pair[1]), String(text));
}

function has(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

function compare(a, b) {
  if (a < b) return -1;
  if (a > b) return 1;
  return 0;
}

function nodeIndex(graph) {
  const byId = new Map();
  for (const node of graph.nodes) byId.set(node.id, node);
  return byId;
}

function isNode(graph, id) {
  return graph.nodes.some((node) => node.id === id);
}

function link(adj, a, b) {
  if (!adj.has(a)) adj.set(a, []);
  adj.get(a).push(b);
}

function adjacency(graph) {
  const adj = new Map();
  for (const edge of graph.edges) {
    link(adj, edge.source, edge.target);
    link(adj, edge.target, edge.source);
  }
  return adj;
}

function neighbours(adj, id) {
  return adj.get(id) || [];
}

export function search(graph, text, limit) {
  const max = limit === undefined ? 20 : limit;
  const q = String(text).trim().toLowerCase();
  if (q === "") return [];
  const hits = [];
  for (const node of graph.nodes) {
    const name = String(node.name).toLowerCase();
    let hit = null;
    if (name === q) {
      hit = { score: 100, match: "name", column: null };
    } else if (name.startsWith(q)) {
      hit = { score: 80, match: "name", column: null };
    } else if (name.includes(q)) {
      hit = { score: 60, match: "name", column: null };
    } else {
      const col = node.columns.find((c) => String(c.name).toLowerCase().includes(q));
      if (col !== undefined) {
        hit = { score: 40, match: "column", column: col.name };
      } else if (String(node.description).toLowerCase().includes(q)) {
        hit = { score: 20, match: "description", column: null };
      }
    }
    if (hit !== null) {
      hits.push({ id: node.id, score: hit.score, match: hit.match, column: hit.column, name: node.name });
    }
  }
  hits.sort((x, y) => y.score - x.score || compare(x.name, y.name));
  return hits.slice(0, max).map((h) => ({ id: h.id, score: h.score, match: h.match, column: h.column }));
}

export function neighborhood(graph, ids, hops) {
  const adj = adjacency(graph);
  const seen = new Set(ids);
  let frontier = [...seen];
  for (let i = 0; i < hops; i++) {
    const next = [];
    for (const id of frontier) {
      for (const m of neighbours(adj, id)) {
        if (!seen.has(m)) {
          seen.add(m);
          next.push(m);
        }
      }
    }
    frontier = next;
  }
  return [...seen].sort();
}

export function shortestPath(graph, a, b) {
  if (a === b) return [a];
  const adj = adjacency(graph);
  const prev = new Map([[a, null]]);
  const queue = [a];
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    for (const m of [...new Set(neighbours(adj, id))].sort()) {
      if (!prev.has(m)) {
        prev.set(m, id);
        if (m === b) {
          const path = [b];
          let cur = id;
          while (cur !== null) {
            path.unshift(cur);
            cur = prev.get(cur);
          }
          return path;
        }
        queue.push(m);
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
  return graph.nodes
    .filter(
      (n) =>
        (schemas.length === 0 || schemas.includes(n.schema)) &&
        (tags.length === 0 || n.tags.some((t) => tags.includes(t))) &&
        (areas.length === 0 || areas.includes(n.subject_area)) &&
        (packages.length === 0 || packages.includes(n.package)) &&
        (!f.changedOnly || n.change !== null)
    )
    .map((n) => n.id)
    .sort();
}

const FILTER_LISTS = ["schemas", "tags", "subjectAreas", "packages"];

export function filtersFrom(pairs) {
  const out = { schemas: [], tags: [], subjectAreas: [], packages: [], changedOnly: false };
  for (const pair of pairs) {
    const key = pair[0];
    if (key === "changedOnly") {
      out.changedOnly = true;
    } else if (FILTER_LISTS.includes(key)) {
      out[key].push(pair[1]);
    }
  }
  return out;
}

function columnKeys(col) {
  const keys = [];
  if (col.pk) keys.push("PK");
  if (col.fk) keys.push("FK");
  if (col.unique) keys.push("UK");
  return keys.join(" ");
}

export function detailHtml(node, graph) {
  const byId = nodeIndex(graph);
  let html = "<h2>" + esc(node.name) + "</h2>";
  html += '<p class="dmt-sub">' + esc(node.schema) + " · " + esc(node.package) + "</p>";
  if (node.description !== "") html += "<p>" + esc(node.description) + "</p>";
  html +=
    '<table class="dmt-cols"><tr><th>column</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr>';
  for (const col of node.columns) {
    html +=
      "<tr><td>" + esc(col.name) +
      "</td><td>" + esc(col.type) +
      "</td><td>" + (col.nullable ? "yes" : "no") +
      "</td><td>" + esc(columnKeys(col)) +
      "</td><td>" + esc(col.classification || "") +
      "</td></tr>";
  }
  html += "</table>";
  const outgoing = graph.edges.filter((e) => e.source === node.id);
  if (outgoing.length > 0) {
    html += "<h3>References</h3><ul>";
    for (const e of outgoing) {
      html += "<li>" + esc(e.name) + " → " + esc(byId.get(e.target).name) + " (" + esc(e.mode || "-") + ")</li>";
    }
    html += "</ul>";
  }
  const incoming = graph.edges.filter((e) => e.target === node.id);
  if (incoming.length > 0) {
    html += "<h3>Referenced by</h3><ul>";
    for (const e of incoming) {
      html += "<li>" + esc(e.name) + " ← " + esc(byId.get(e.source).name) + " (" + esc(e.mode || "-") + ")</li>";
    }
    html += "</ul>";
  }
  const models = node.dbt.models;
  if (models.length > 0) {
    html += "<h3>dbt</h3><ul>";
    for (const model of models) html += "<li>" + esc(model) + "</li>";
    html += "</ul>";
  }
  return html;
}

export function resultsHtml(hits, graph) {
  const byId = nodeIndex(graph);
  return hits
    .map((hit) => {
      const small = hit.column != null ? " <small>" + esc(hit.column) + "</small>" : "";
      return '<li class="dmt-result" data-id="' + esc(hit.id) + '">' + esc(byId.get(hit.id).name) + small + "</li>";
    })
    .join("");
}

const HASH_KEYS = ["focus", "hops", "q", "path"];

const HASH_PARSE = {
  focus: (v) => decodeURIComponent(v),
  hops: (v) => Number(decodeURIComponent(v)),
  q: (v) => decodeURIComponent(v),
  path: (v) => v.split(",").map((p) => decodeURIComponent(p)),
};

const HASH_FORMAT = {
  focus: (v) => encodeURIComponent(String(v)),
  hops: (v) => encodeURIComponent(String(v)),
  q: (v) => encodeURIComponent(String(v)),
  path: (v) => v.map((p) => encodeURIComponent(p)).join(","),
};

export function parseHash(hash) {
  const body = String(hash).replace(new RegExp("^#"), "");
  const raw = {};
  for (const part of body.split("&")) {
    const pieces = part.split("=");
    raw[pieces[0]] = pieces.slice(1).join("=");
  }
  const out = {};
  for (const key of HASH_KEYS) {
    if (has(raw, key)) out[key] = HASH_PARSE[key](raw[key]);
  }
  return out;
}

export function formatHash(state) {
  const parts = [];
  for (const key of HASH_KEYS) {
    const v = state[key];
    if (v == null || String(v) === "") continue;
    parts.push(key + "=" + HASH_FORMAT[key](v));
  }
  return parts.length > 0 ? "#" + parts.join("&") : "";
}

export function initialState() {
  return { focus: null, hops: 1, q: "", path: [], selected: null };
}

function unchanged(state) {
  return { state: { ...state }, effects: [] };
}

function highlight(ids) {
  return { type: "viewer", event: { type: "highlight", ids } };
}

function detailEffect(graph, id) {
  return { type: "detail", html: detailHtml(nodeIndex(graph).get(id), graph) };
}

function resultsEffect(graph, text) {
  return { type: "results", html: resultsHtml(search(graph, text), graph) };
}

function hashEffect(state) {
  const value = formatHash({
    focus: state.focus,
    hops: state.focus === null ? null : state.hops,
    q: state.q,
    path: state.path,
  });
  return { type: "hash", value: value || "#" };
}

function focusing(graph, id, hops) {
  const ids = neighborhood(graph, [id], hops);
  return [
    highlight(ids),
    { type: "viewer", event: { type: "fit", ids: ids.slice() } },
    detailEffect(graph, id),
  ];
}

const INPUT_TAGS = ["INPUT", "TEXTAREA", "SELECT"];

const KEY_EFFECTS = {
  "/": () => [{ type: "focusSearch" }],
  f: () => [{ type: "viewer", event: { type: "fit" } }],
};

const HANDLERS = {
  load(state, event, graph) {
    const h = parseHash(event.hash);
    const focus = isNode(graph, h.focus) ? h.focus : null;
    const hops = h.hops ?? 1;
    const q = h.q ?? "";
    const path = (h.path ?? []).filter((id) => isNode(graph, id));
    const next = { ...state, focus, hops, q, path, selected: focus };
    let effects = [];
    if (q !== "") effects.push({ type: "searchText", text: q }, resultsEffect(graph, q));
    if (focus !== null) effects = effects.concat(focusing(graph, focus, hops));
    if (path.length > 0) effects.push(highlight(path));
    return { state: next, effects };
  },
  search(state, event, graph) {
    const next = { ...state, q: event.text };
    return { state: next, effects: [resultsEffect(graph, event.text), hashEffect(next)] };
  },
  choose(state, event, graph) {
    const id = event.id;
    if (!isNode(graph, id)) return unchanged(state);
    const next = { ...state, focus: id, selected: id, path: [] };
    return { state: next, effects: focusing(graph, id, next.hops).concat([hashEffect(next)]) };
  },
  select(state, event, graph) {
    const id = event.id;
    if (!isNode(graph, id)) return unchanged(state);
    if (event.shift && state.selected !== null && state.selected !== id) {
      const next = { ...state, path: shortestPath(graph, state.selected, id) };
      return { state: next, effects: [highlight(next.path), hashEffect(next)] };
    }
    return { state: { ...state, selected: id }, effects: [detailEffect(graph, id)] };
  },
  key(state, event) {
    if (event.key === "Escape") {
      const next = { ...state, focus: null, selected: null, q: "", path: [] };
      return {
        state: next,
        effects: [
          highlight([]),
          { type: "searchText", text: "" },
          { type: "results", html: "" },
          hashEffect(next),
        ],
      };
    }
    if (INPUT_TAGS.includes(event.tag)) return unchanged(state);
    const effects = has(KEY_EFFECTS, event.key) ? KEY_EFFECTS[event.key]() : [];
    return { state: { ...state }, effects };
  },
  filters(state, event, graph) {
    const f = event.filters;
    const any = FILTER_LISTS.some((k) => (f[k] || []).length > 0);
    const ids = any || f.changedOnly === true ? applyFilters(graph, f) : null;
    return { state: { ...state }, effects: [{ type: "viewer", event: { type: "visible", ids } }] };
  },
  columnMode(state, event) {
    return { state: { ...state }, effects: [{ type: "viewer", event: { type: "columnMode", mode: event.mode } }] };
  },
};

export function reduce(state, event, graph) {
  if (!has(HANDLERS, event.type)) return unchanged(state);
  return HANDLERS[event.type](state, event, graph);
}

export function init(document) {
  const view = document.defaultView;
  const data = JSON.parse(document.querySelector("#dmt-data").textContent);
  const graph = data.graph;
  const searchBox = document.querySelector("#dmt-search");
  const detailHost = document.querySelector("#dmt-detail");
  const resultsHost = document.querySelector("#dmt-results");
  const filtersHost = document.querySelector("#dmt-filters");
  const columnModeBox = document.querySelector("#dmt-column-mode");
  let state = initialState();

  const effects = {
    viewer: (effect) =>
      document.dispatchEvent(new view.CustomEvent("dmt:viewer", { detail: effect.event })),
    detail: (effect) => {
      detailHost.innerHTML = effect.html;
    },
    results: (effect) => {
      resultsHost.innerHTML = effect.html;
      resultsHost.querySelectorAll(".dmt-result").forEach((el) =>
        el.addEventListener("click", () => apply({ type: "choose", id: el.getAttribute("data-id") }))
      );
    },
    searchText: (effect) => {
      searchBox.value = effect.text;
    },
    hash: (effect) => view.history.replaceState(null, "", effect.value),
    focusSearch: () => searchBox.focus(),
  };

  function apply(event) {
    const out = reduce(state, event, graph);
    state = out.state;
    out.effects.forEach((effect) => effects[effect.type](effect));
  }

  searchBox.addEventListener("input", () => apply({ type: "search", text: searchBox.value }));
  document.addEventListener("dmt:select", (ev) => apply({ ...ev.detail, type: "select" }));
  document.addEventListener("keydown", (ev) => apply({ type: "key", key: ev.key, tag: ev.target.tagName }));
  filtersHost.addEventListener("change", () =>
    apply({
      type: "filters",
      filters: filtersFrom(
        Array.from(filtersHost.querySelectorAll("input:checked")).map((box) => [
          box.getAttribute("data-filter"),
          box.value,
        ])
      ),
    })
  );
  columnModeBox.addEventListener("change", () => apply({ type: "columnMode", mode: columnModeBox.value }));
  apply({ type: "load", hash: document.location.hash });
}
