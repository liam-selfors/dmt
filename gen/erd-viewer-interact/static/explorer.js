// ERD explorer: search, focus, paths, filters, detail panel, keys, URL state.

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

function compareText(x, y) {
  if (x < y) return -1;
  if (x > y) return 1;
  return 0;
}

function nodeById(graph, id) {
  return graph.nodes.find((n) => n.id === id);
}

function isNode(graph, id) {
  return graph.nodes.some((n) => n.id === id);
}

function adjacency(graph) {
  const adj = new Map();
  const link = (a, b) => {
    if (!adj.has(a)) adj.set(a, new Set());
    adj.get(a).add(b);
  };
  graph.edges.forEach((e) => {
    link(e.source, e.target);
    link(e.target, e.source);
  });
  return adj;
}

function neighboursOf(adj, id) {
  return [...(adj.get(id) || [])].sort();
}

export function search(graph, text, limit) {
  const max = limit === undefined ? 20 : limit;
  const t = text.trim().toLowerCase();
  if (t === "") return [];
  const hits = [];
  graph.nodes.forEach((node) => {
    const name = node.name.toLowerCase();
    let hit = null;
    if (name === t) {
      hit = { id: node.id, score: 100, match: "name", column: null };
    } else if (name.startsWith(t)) {
      hit = { id: node.id, score: 80, match: "name", column: null };
    } else if (name.includes(t)) {
      hit = { id: node.id, score: 60, match: "name", column: null };
    } else {
      const col = node.columns.find((c) => c.name.toLowerCase().includes(t));
      if (col !== undefined) {
        hit = { id: node.id, score: 40, match: "column", column: col.name };
      } else if (node.description.toLowerCase().includes(t)) {
        hit = { id: node.id, score: 20, match: "description", column: null };
      }
    }
    if (hit !== null) hits.push({ name: node.name, hit });
  });
  hits.sort((x, y) => y.hit.score - x.hit.score || compareText(x.name, y.name));
  return hits.slice(0, max).map((h) => h.hit);
}

export function neighborhood(graph, ids, hops) {
  const adj = adjacency(graph);
  const seen = new Set(ids);
  let frontier = [...ids];
  for (let h = 0; h < hops; h++) {
    const next = [];
    frontier.forEach((id) => {
      neighboursOf(adj, id).forEach((nb) => {
        if (!seen.has(nb)) {
          seen.add(nb);
          next.push(nb);
        }
      });
    });
    frontier = next;
  }
  return [...seen].sort();
}

export function shortestPath(graph, a, b) {
  if (a === b) return [a];
  const adj = adjacency(graph);
  const prev = new Map([[a, null]]);
  let frontier = [a];
  while (frontier.length > 0) {
    const next = [];
    for (const id of frontier) {
      for (const nb of neighboursOf(adj, id)) {
        if (prev.has(nb)) continue;
        prev.set(nb, id);
        if (nb === b) {
          const path = [];
          let cur = b;
          while (cur !== null) {
            path.unshift(cur);
            cur = prev.get(cur);
          }
          return path;
        }
        next.push(nb);
      }
    }
    frontier = next;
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
        (f.changedOnly !== true || n.change !== null)
    )
    .map((n) => n.id)
    .sort();
}

export function filtersFrom(pairs) {
  const lists = { schemas: [], tags: [], subjectAreas: [], packages: [] };
  let changedOnly = false;
  pairs.forEach((pair) => {
    if (pair[0] === "changedOnly") {
      changedOnly = true;
    } else if (Object.prototype.hasOwnProperty.call(lists, pair[0])) {
      lists[pair[0]].push(pair[1]);
    }
  });
  return {
    schemas: lists.schemas,
    tags: lists.tags,
    subjectAreas: lists.subjectAreas,
    packages: lists.packages,
    changedOnly,
  };
}

export function detailHtml(node, graph) {
  let html = `<h2>${esc(node.name)}</h2><p class="dmt-sub">${esc(node.schema)} · ${esc(node.package)}</p>`;
  if (node.description !== "") html += `<p>${esc(node.description)}</p>`;
  html +=
    '<table class="dmt-cols"><tr><th>column</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr>';
  node.columns.forEach((c) => {
    const keys = [];
    if (c.pk) keys.push("PK");
    if (c.fk) keys.push("FK");
    if (c.unique) keys.push("UK");
    html +=
      `<tr><td>${esc(c.name)}</td><td>${esc(c.type)}</td><td>${c.nullable ? "yes" : "no"}</td>` +
      `<td>${esc(keys.join(" "))}</td><td>${esc(c.classification || "")}</td></tr>`;
  });
  html += "</table>";
  const outgoing = graph.edges.filter((e) => e.source === node.id);
  if (outgoing.length > 0) {
    html += "<h3>References</h3><ul>";
    outgoing.forEach((e) => {
      html += `<li>${esc(e.name)} → ${esc(nodeById(graph, e.target).name)} (${esc(e.mode || "-")})</li>`;
    });
    html += "</ul>";
  }
  const incoming = graph.edges.filter((e) => e.target === node.id);
  if (incoming.length > 0) {
    html += "<h3>Referenced by</h3><ul>";
    incoming.forEach((e) => {
      html += `<li>${esc(e.name)} ← ${esc(nodeById(graph, e.source).name)} (${esc(e.mode || "-")})</li>`;
    });
    html += "</ul>";
  }
  const models = node.dbt.models;
  if (models.length > 0) {
    html += "<h3>dbt</h3><ul>";
    models.forEach((m) => {
      html += `<li>${esc(m)}</li>`;
    });
    html += "</ul>";
  }
  return html;
}

export function resultsHtml(hits, graph) {
  return hits
    .map((hit) => {
      const small = hit.column != null ? ` <small>${esc(hit.column)}</small>` : "";
      return `<li class="dmt-result" data-id="${esc(hit.id)}">${esc(nodeById(graph, hit.id).name)}${small}</li>`;
    })
    .join("");
}

export function parseHash(hash) {
  const body = hash.replace(new RegExp("^#"), "");
  const out = {};
  body
    .split("&")
    .filter((part) => part !== "")
    .forEach((part) => {
      const i = part.indexOf("=");
      const key = decodeURIComponent(part.slice(0, i));
      const raw = part.slice(i + 1);
      if (key === "hops") {
        out.hops = Number(decodeURIComponent(raw));
      } else if (key === "path") {
        out.path = raw.split(",").map((v) => decodeURIComponent(v));
      } else {
        out[key] = decodeURIComponent(raw);
      }
    });
  return out;
}

export function formatHash(state) {
  const parts = [];
  ["focus", "hops", "q", "path"].forEach((key) => {
    const v = state[key];
    if (v === undefined || v === null || v === "") return;
    if (Array.isArray(v)) {
      if (v.length === 0) return;
      parts.push(`${key}=${v.map((id) => encodeURIComponent(id)).join(",")}`);
    } else {
      parts.push(`${key}=${encodeURIComponent(String(v))}`);
    }
  });
  return parts.length > 0 ? `#${parts.join("&")}` : "";
}

export function initialState() {
  return { focus: null, hops: 1, q: "", path: [], selected: null };
}

function viewer(event) {
  return { type: "viewer", event };
}

function hashEffect(state) {
  const value = formatHash({
    focus: state.focus,
    hops: state.focus !== null ? state.hops : null,
    q: state.q,
    path: state.path,
  });
  return { type: "hash", value: value === "" ? "#" : value };
}

function focusing(graph, id, hops) {
  const ids = neighborhood(graph, [id], hops);
  return [
    viewer({ type: "highlight", ids }),
    viewer({ type: "fit", ids: ids.slice() }),
    { type: "detail", html: detailHtml(nodeById(graph, id), graph) },
  ];
}

function unchanged(state) {
  return { state: { ...state }, effects: [] };
}

const FORM_TAGS = ["INPUT", "TEXTAREA", "SELECT"];
const FILTER_LISTS = ["schemas", "tags", "subjectAreas", "packages"];

const REDUCERS = {
  load(state, event, graph) {
    const p = parseHash(event.hash);
    const focus = isNode(graph, p.focus) ? p.focus : null;
    const next = {
      focus,
      hops: p.hops !== undefined ? p.hops : 1,
      q: p.q !== undefined ? p.q : "",
      path: p.path !== undefined ? p.path : [],
      selected: focus,
    };
    const effects = [];
    if (next.q !== "") {
      effects.push({ type: "searchText", text: next.q });
      effects.push({ type: "results", html: resultsHtml(search(graph, next.q), graph) });
    }
    if (focus !== null) effects.push(...focusing(graph, focus, next.hops));
    if (next.path.length > 0) effects.push(viewer({ type: "highlight", ids: next.path.slice() }));
    return { state: next, effects };
  },
  search(state, event, graph) {
    const next = { ...state, q: event.text };
    return {
      state: next,
      effects: [{ type: "results", html: resultsHtml(search(graph, event.text), graph) }, hashEffect(next)],
    };
  },
  choose(state, event, graph) {
    if (!isNode(graph, event.id)) return unchanged(state);
    const next = { ...state, focus: event.id, selected: event.id, path: [] };
    return { state: next, effects: [...focusing(graph, event.id, next.hops), hashEffect(next)] };
  },
  select(state, event, graph) {
    if (!isNode(graph, event.id)) return unchanged(state);
    if (event.shift && state.selected !== null && state.selected !== event.id) {
      const path = shortestPath(graph, state.selected, event.id);
      const next = { ...state, path };
      return { state: next, effects: [viewer({ type: "highlight", ids: path.slice() }), hashEffect(next)] };
    }
    const next = { ...state, selected: event.id };
    return { state: next, effects: [{ type: "detail", html: detailHtml(nodeById(graph, event.id), graph) }] };
  },
  key(state, event) {
    if (event.key === "Escape") {
      const next = { ...state, focus: null, selected: null, q: "", path: [] };
      return {
        state: next,
        effects: [
          viewer({ type: "highlight", ids: [] }),
          { type: "searchText", text: "" },
          { type: "results", html: "" },
          hashEffect(next),
        ],
      };
    }
    if (FORM_TAGS.includes(event.tag)) return unchanged(state);
    if (event.key === "/") return { state: { ...state }, effects: [{ type: "focusSearch" }] };
    if (event.key === "f") return { state: { ...state }, effects: [viewer({ type: "fit" })] };
    return unchanged(state);
  },
  filters(state, event, graph) {
    const f = event.filters;
    const empty = FILTER_LISTS.every((k) => (f[k] || []).length === 0) && f.changedOnly !== true;
    const ids = empty ? null : applyFilters(graph, f);
    return { state: { ...state }, effects: [viewer({ type: "visible", ids })] };
  },
  columnMode(state, event) {
    return { state: { ...state }, effects: [viewer({ type: "columnMode", mode: event.mode })] };
  },
};

export function reduce(state, event, graph) {
  if (!Object.prototype.hasOwnProperty.call(REDUCERS, event.type)) return unchanged(state);
  return REDUCERS[event.type](state, event, graph);
}

export function init(document) {
  const graph = JSON.parse(document.querySelector("#dmt-data").textContent).graph;
  const searchBox = document.querySelector("#dmt-search");
  const detailBox = document.querySelector("#dmt-detail");
  const resultsBox = document.querySelector("#dmt-results");
  const filtersBox = document.querySelector("#dmt-filters");
  const columnModeBox = document.querySelector("#dmt-column-mode");
  const box = { state: initialState() };
  const apply = {
    viewer: function (effect) {
      document.dispatchEvent(new CustomEvent("dmt:viewer", { detail: effect.event }));
    },
    detail: function (effect) {
      detailBox.innerHTML = effect.html;
    },
    results: function (effect) {
      resultsBox.innerHTML = effect.html;
      resultsBox.querySelectorAll(".dmt-result").forEach(function (item) {
        item.addEventListener("click", function () {
          feed({ type: "choose", id: item.getAttribute("data-id") });
        });
      });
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
  function feed(event) {
    const out = reduce(box.state, event, graph);
    box.state = out.state;
    out.effects.forEach(function (effect) {
      apply[effect.type](effect);
    });
  }
  searchBox.addEventListener("input", function () {
    feed({ type: "search", text: searchBox.value });
  });
  document.addEventListener("dmt:select", function (ev) {
    feed({ type: "select", id: ev.detail.id, shift: ev.detail.shift });
  });
  document.addEventListener("keydown", function (ev) {
    feed({ type: "key", key: ev.key, tag: ev.target.tagName });
  });
  filtersBox.addEventListener("change", function () {
    const pairs = Array.from(filtersBox.querySelectorAll("input:checked")).map(function (input) {
      return [input.getAttribute("data-filter"), input.value];
    });
    feed({ type: "filters", filters: filtersFrom(pairs) });
  });
  columnModeBox.addEventListener("change", function () {
    feed({ type: "columnMode", mode: columnModeBox.value });
  });
  feed({ type: "load", hash: location.hash });
}
