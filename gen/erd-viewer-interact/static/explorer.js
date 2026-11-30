// ERD explorer: search, focus, paths, filters, detail panel, keys and URL state.
// Every decision is a pure export; init(document) only wires the page to them.

const LIST_KEYS = ["schemas", "tags", "subjectAreas", "packages"];
const FORM_TAGS = ["INPUT", "TEXTAREA", "SELECT"];

function esc(text) {
  return String(text)
    .split("&").join("&amp;")
    .split("<").join("&lt;")
    .split(">").join("&gt;")
    .split("\"").join("&quot;")
    .split("'").join("&#39;");
}

function nodeMap(graph) {
  return new Map(graph.nodes.map((n) => [n.id, n]));
}

function adjacency(graph) {
  const sets = new Map(graph.nodes.map((n) => [n.id, new Set()]));
  for (const e of graph.edges) {
    sets.get(e.source).add(e.target);
    sets.get(e.target).add(e.source);
  }
  return new Map([...sets].map(([id, s]) => [id, [...s].sort()]));
}

function scoreNode(node, t) {
  const name = node.name.toLowerCase();
  if (name === t) {
    return { id: node.id, name: node.name, score: 100, match: "name", column: null };
  }
  if (name.startsWith(t)) {
    return { id: node.id, name: node.name, score: 80, match: "name", column: null };
  }
  if (name.includes(t)) {
    return { id: node.id, name: node.name, score: 60, match: "name", column: null };
  }
  const col = node.columns.find((c) => c.name.toLowerCase().includes(t));
  if (col !== undefined) {
    return { id: node.id, name: node.name, score: 40, match: "column", column: col.name };
  }
  if (node.description.toLowerCase().includes(t)) {
    return { id: node.id, name: node.name, score: 20, match: "description", column: null };
  }
  return null;
}

function byScoreThenName(a, b) {
  if (a.score !== b.score) {
    return b.score - a.score;
  }
  if (a.name < b.name) {
    return -1;
  }
  if (a.name > b.name) {
    return 1;
  }
  return 0;
}

export function search(graph, text, limit) {
  const lim = limit ?? 20;
  const t = String(text).trim().toLowerCase();
  if (t === "") {
    return [];
  }
  const hits = [];
  for (const node of graph.nodes) {
    const hit = scoreNode(node, t);
    if (hit !== null) {
      hits.push(hit);
    }
  }
  hits.sort(byScoreThenName);
  return hits.slice(0, lim).map((h) => ({ id: h.id, score: h.score, match: h.match, column: h.column }));
}

export function neighborhood(graph, ids, hops) {
  const adj = adjacency(graph);
  const seen = new Set(ids);
  let frontier = [...seen];
  for (let step = 0; step < hops; step += 1) {
    const next = [];
    for (const id of frontier) {
      for (const m of adj.get(id) ?? []) {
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

function tracePath(parent, end) {
  const out = [];
  let cur = end;
  while (cur !== null) {
    out.push(cur);
    cur = parent.get(cur);
  }
  return out.reverse();
}

export function shortestPath(graph, a, b) {
  if (a === b) {
    return [a];
  }
  const adj = adjacency(graph);
  const parent = new Map([[a, null]]);
  const queue = [a];
  for (let i = 0; i < queue.length; i += 1) {
    const cur = queue[i];
    for (const m of adj.get(cur) ?? []) {
      if (!parent.has(m)) {
        parent.set(m, cur);
        if (m === b) {
          return tracePath(parent, b);
        }
        queue.push(m);
      }
    }
  }
  return [];
}

export function applyFilters(graph, f) {
  const schemas = f.schemas ?? [];
  const tags = f.tags ?? [];
  const areas = f.subjectAreas ?? [];
  const packages = f.packages ?? [];
  const changedOnly = f.changedOnly === true;
  return graph.nodes
    .filter((n) => schemas.length === 0 || schemas.includes(n.schema))
    .filter((n) => tags.length === 0 || n.tags.some((t) => tags.includes(t)))
    .filter((n) => areas.length === 0 || areas.includes(n.subject_area))
    .filter((n) => packages.length === 0 || packages.includes(n.package))
    .filter((n) => !changedOnly || n.change !== null)
    .map((n) => n.id)
    .sort();
}

export function filtersFrom(pairs) {
  const out = { schemas: [], tags: [], subjectAreas: [], packages: [], changedOnly: false };
  for (const [key, value] of pairs) {
    if (key === "changedOnly") {
      out.changedOnly = true;
    } else if (LIST_KEYS.includes(key)) {
      out[key].push(value);
    }
  }
  return out;
}

function columnKeys(col) {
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
  return keys.join(" ");
}

export function detailHtml(node, graph) {
  const names = nodeMap(graph);
  const parts = [];
  parts.push(`<h2>${esc(node.name)}</h2><p class="dmt-sub">${esc(node.schema)} · ${esc(node.package)}</p>`);
  if (node.description !== "") {
    parts.push(`<p>${esc(node.description)}</p>`);
  }
  parts.push("<table class=\"dmt-cols\"><tr><th>column</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr>");
  for (const col of node.columns) {
    parts.push(
      `<tr><td>${esc(col.name)}</td><td>${esc(col.type)}</td><td>${col.nullable ? "yes" : "no"}</td>`
        + `<td>${esc(columnKeys(col))}</td><td>${esc(col.classification ?? "")}</td></tr>`,
    );
  }
  parts.push("</table>");
  const outgoing = graph.edges.filter((e) => e.source === node.id);
  if (outgoing.length > 0) {
    parts.push("<h3>References</h3><ul>");
    for (const e of outgoing) {
      parts.push(`<li>${esc(e.name)} → ${esc(names.get(e.target).name)} (${esc(e.mode || "-")})</li>`);
    }
    parts.push("</ul>");
  }
  const incoming = graph.edges.filter((e) => e.target === node.id);
  if (incoming.length > 0) {
    parts.push("<h3>Referenced by</h3><ul>");
    for (const e of incoming) {
      parts.push(`<li>${esc(e.name)} ← ${esc(names.get(e.source).name)} (${esc(e.mode || "-")})</li>`);
    }
    parts.push("</ul>");
  }
  const models = node.dbt.models;
  if (models.length > 0) {
    parts.push("<h3>dbt</h3><ul>");
    for (const m of models) {
      parts.push(`<li>${esc(m)}</li>`);
    }
    parts.push("</ul>");
  }
  return parts.join("");
}

export function resultsHtml(hits, graph) {
  const names = nodeMap(graph);
  return hits
    .map((h) => {
      const small = h.column ? ` <small>${esc(h.column)}</small>` : "";
      return `<li class="dmt-result" data-id="${esc(h.id)}">${esc(names.get(h.id).name)}${small}</li>`;
    })
    .join("");
}

const HASH_DECODERS = {
  focus: (v) => decodeURIComponent(v),
  hops: (v) => Number(v),
  q: (v) => decodeURIComponent(v),
  path: (v) => v.split(",").map((p) => decodeURIComponent(p)),
};

export function parseHash(hash) {
  const body = String(hash).replace(new RegExp("^#"), "");
  const out = {};
  for (const part of body.split("&")) {
    const [key, ...rest] = part.split("=");
    if (Object.hasOwn(HASH_DECODERS, key)) {
      out[key] = HASH_DECODERS[key](rest.join("="));
    }
  }
  return out;
}

const HASH_ENCODERS = [
  ["focus", (v) => encodeURIComponent(v)],
  ["hops", (v) => String(v)],
  ["q", (v) => encodeURIComponent(v)],
  ["path", (v) => v.map((p) => encodeURIComponent(p)).join(",")],
];

function isBlank(v) {
  return v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0);
}

export function formatHash(state) {
  const parts = [];
  for (const [key, encode] of HASH_ENCODERS) {
    const v = state[key];
    if (!isBlank(v)) {
      parts.push(`${key}=${encode(v)}`);
    }
  }
  if (parts.length === 0) {
    return "";
  }
  return `#${parts.join("&")}`;
}

export function initialState() {
  return { focus: null, hops: 1, q: "", path: [], selected: null };
}

function hashEffect(state) {
  const h = { focus: state.focus, q: state.q, path: state.path };
  if (state.focus !== null) {
    h.hops = state.hops;
  }
  const value = formatHash(h);
  return { type: "hash", value: value === "" ? "#" : value };
}

function focusing(graph, node, hops) {
  const ids = neighborhood(graph, [node.id], hops);
  return [
    { type: "viewer", event: { type: "highlight", ids } },
    { type: "viewer", event: { type: "fit", ids: [...ids] } },
    { type: "detail", html: detailHtml(node, graph) },
  ];
}

function unchanged(state) {
  return { state: { ...state }, effects: [] };
}

function reduceLoad(state, event, graph) {
  const names = nodeMap(graph);
  const p = parseHash(event.hash);
  const focus = names.has(p.focus) ? p.focus : null;
  const hops = p.hops ?? 1;
  const q = p.q ?? "";
  const path = (p.path ?? []).filter((id) => names.has(id));
  const next = { ...state, focus, hops, q, path: [...path], selected: focus };
  const effects = [];
  if (q !== "") {
    effects.push({ type: "searchText", text: q });
    effects.push({ type: "results", html: resultsHtml(search(graph, q), graph) });
  }
  if (focus !== null) {
    effects.push(...focusing(graph, names.get(focus), hops));
  }
  if (path.length > 0) {
    effects.push({ type: "viewer", event: { type: "highlight", ids: [...path] } });
  }
  return { state: next, effects };
}

function reduceSearch(state, event, graph) {
  const next = { ...state, q: event.text };
  return {
    state: next,
    effects: [
      { type: "results", html: resultsHtml(search(graph, event.text), graph) },
      hashEffect(next),
    ],
  };
}

function reduceChoose(state, event, graph) {
  const names = nodeMap(graph);
  if (!names.has(event.id)) {
    return unchanged(state);
  }
  const next = { ...state, focus: event.id, selected: event.id, path: [] };
  return {
    state: next,
    effects: [...focusing(graph, names.get(event.id), next.hops), hashEffect(next)],
  };
}

function reduceSelect(state, event, graph) {
  const names = nodeMap(graph);
  if (!names.has(event.id)) {
    return unchanged(state);
  }
  if (event.shift && state.selected !== null && state.selected !== event.id) {
    const path = shortestPath(graph, state.selected, event.id);
    const next = { ...state, path };
    return {
      state: next,
      effects: [{ type: "viewer", event: { type: "highlight", ids: [...path] } }, hashEffect(next)],
    };
  }
  const next = { ...state, selected: event.id };
  return { state: next, effects: [{ type: "detail", html: detailHtml(names.get(event.id), graph) }] };
}

const KEY_EFFECTS = {
  "/": () => [{ type: "focusSearch" }],
  f: () => [{ type: "viewer", event: { type: "fit" } }],
};

function reduceKey(state, event) {
  if (event.key === "Escape") {
    const next = { ...state, focus: null, selected: null, q: "", path: [] };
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
  if (FORM_TAGS.includes(event.tag) || !Object.hasOwn(KEY_EFFECTS, event.key)) {
    return unchanged(state);
  }
  return { state: { ...state }, effects: KEY_EFFECTS[event.key]() };
}

function reduceFilters(state, event, graph) {
  const f = event.filters;
  const empty = LIST_KEYS.every((k) => (f[k] ?? []).length === 0) && f.changedOnly !== true;
  const ids = empty ? null : applyFilters(graph, f);
  return { state: { ...state }, effects: [{ type: "viewer", event: { type: "visible", ids } }] };
}

function reduceColumnMode(state, event) {
  return {
    state: { ...state },
    effects: [{ type: "viewer", event: { type: "columnMode", mode: event.mode } }],
  };
}

const REDUCERS = {
  load: reduceLoad,
  search: reduceSearch,
  choose: reduceChoose,
  select: reduceSelect,
  key: reduceKey,
  filters: reduceFilters,
  columnMode: reduceColumnMode,
};

export function reduce(state, event, graph) {
  if (!Object.hasOwn(REDUCERS, event.type)) {
    return unchanged(state);
  }
  return REDUCERS[event.type](state, event, graph);
}

export function init(document) {
  const data = JSON.parse(document.querySelector("#dmt-data").textContent);
  const graph = data.graph;
  const searchBox = document.querySelector("#dmt-search");
  const detailEl = document.querySelector("#dmt-detail");
  const resultsEl = document.querySelector("#dmt-results");
  const filtersEl = document.querySelector("#dmt-filters");
  const columnModeEl = document.querySelector("#dmt-column-mode");
  const box = { state: initialState() };
  const apply = {
    viewer: (e) => document.dispatchEvent(new CustomEvent("dmt:viewer", { detail: e.event })),
    detail: (e) => {
      detailEl.innerHTML = e.html;
    },
    results: (e) => {
      resultsEl.innerHTML = e.html;
      resultsEl.querySelectorAll(".dmt-result").forEach((el) => {
        el.addEventListener("click", () => feed({ type: "choose", id: el.getAttribute("data-id") }));
      });
    },
    searchText: (e) => {
      searchBox.value = e.text;
    },
    hash: (e) => history.replaceState(null, "", e.value),
    focusSearch: () => searchBox.focus(),
  };
  function feed(event) {
    const out = reduce(box.state, event, graph);
    box.state = out.state;
    out.effects.forEach((e) => apply[e.type](e));
  }
  searchBox.addEventListener("input", () => feed({ type: "search", text: searchBox.value }));
  document.addEventListener("dmt:select", (ev) => feed({ type: "select", id: ev.detail.id, shift: ev.detail.shift }));
  document.addEventListener("keydown", (ev) => feed({ type: "key", key: ev.key, tag: ev.target.tagName }));
  filtersEl.addEventListener("change", () => feed({
    type: "filters",
    filters: filtersFrom(Array.from(
      filtersEl.querySelectorAll("input[type=\"checkbox\"]:checked"),
      (b) => [b.getAttribute("data-filter"), b.value],
    )),
  }));
  columnModeEl.addEventListener("change", () => feed({ type: "columnMode", mode: columnModeEl.value }));
  feed({ type: "load", hash: location.hash });
}
