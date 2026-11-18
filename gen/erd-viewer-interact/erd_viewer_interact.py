"""ERD viewer interaction: browser-side exploration JavaScript for the interactive ERD."""

_SCRIPT = r"""
(function () {
  "use strict";
  var DMT = globalThis.DMT = globalThis.DMT || {};

  function escapeHtml(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function nodesById(graph) {
    var map = {};
    graph.nodes.forEach(function (n) { map[n.id] = n; });
    return map;
  }

  function adjacency(graph) {
    var adj = {};
    graph.nodes.forEach(function (n) { adj[n.id] = new Set(); });
    graph.edges.forEach(function (e) {
      if (!adj[e.source]) adj[e.source] = new Set();
      if (!adj[e.target]) adj[e.target] = new Set();
      adj[e.source].add(e.target);
      adj[e.target].add(e.source);
    });
    return adj;
  }

  function cmp(a, b) {
    return a < b ? -1 : (a > b ? 1 : 0);
  }

  function search(graph, text, limit) {
    if (limit === undefined) limit = 20;
    var q = String(text == null ? "" : text).trim().toLowerCase();
    if (!q) return [];
    var found = [];
    var nodes = graph.nodes;
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      var name = String(node.name || "").toLowerCase();
      var hit = null;
      if (name === q) {
        hit = {id: node.id, score: 100, match: "name", column: null};
      } else if (name.startsWith(q)) {
        hit = {id: node.id, score: 80, match: "name", column: null};
      } else if (name.indexOf(q) !== -1) {
        hit = {id: node.id, score: 60, match: "name", column: null};
      } else {
        var cols = node.columns || [];
        for (var j = 0; j < cols.length; j++) {
          if (String(cols[j].name || "").toLowerCase().indexOf(q) !== -1) {
            hit = {id: node.id, score: 40, match: "column", column: cols[j].name};
            break;
          }
        }
        if (!hit && String(node.description || "").toLowerCase().indexOf(q) !== -1) {
          hit = {id: node.id, score: 20, match: "description", column: null};
        }
      }
      if (hit) found.push({hit: hit, name: String(node.name || "")});
    }
    found.sort(function (a, b) {
      return (b.hit.score - a.hit.score) || cmp(a.name, b.name) || cmp(a.hit.id, b.hit.id);
    });
    return found.slice(0, limit).map(function (f) { return f.hit; });
  }

  function neighborhood(graph, ids, hops) {
    var adj = adjacency(graph);
    var seen = new Set(ids);
    var frontier = ids.slice();
    for (var h = 0; h < hops; h++) {
      var next = [];
      frontier.forEach(function (id) {
        (adj[id] || new Set()).forEach(function (n) {
          if (!seen.has(n)) { seen.add(n); next.push(n); }
        });
      });
      frontier = next;
    }
    return Array.from(seen).sort(cmp);
  }

  function shortestPath(graph, a, b) {
    if (a === b) return [a];
    var adj = adjacency(graph);
    var parent = {};
    parent[a] = null;
    var queue = [a];
    while (queue.length) {
      var cur = queue.shift();
      var ns = Array.from(adj[cur] || []).sort(cmp);
      for (var i = 0; i < ns.length; i++) {
        var n = ns[i];
        if (Object.prototype.hasOwnProperty.call(parent, n)) continue;
        parent[n] = cur;
        if (n === b) {
          var path = [b];
          var p = cur;
          while (p !== null) { path.unshift(p); p = parent[p]; }
          return path;
        }
        queue.push(n);
      }
    }
    return [];
  }

  function nonEmpty(list) {
    return Array.isArray(list) && list.length > 0;
  }

  function applyFilters(graph, f) {
    f = f || {};
    return graph.nodes.filter(function (n) {
      if (nonEmpty(f.schemas) && f.schemas.indexOf(n.schema) === -1) return false;
      if (nonEmpty(f.tags) && !(n.tags || []).some(function (t) { return f.tags.indexOf(t) !== -1; })) return false;
      if (nonEmpty(f.subjectAreas) && f.subjectAreas.indexOf(n.subject_area) === -1) return false;
      if (nonEmpty(f.packages) && f.packages.indexOf(n.package) === -1) return false;
      if (f.changedOnly && n.change == null) return false;
      return true;
    }).map(function (n) { return n.id; }).sort(cmp);
  }

  function fkItem(edge, other) {
    var mode = edge.mode == null ? "" : ' <span class="dmt-mode">' + escapeHtml(edge.mode) + "</span>";
    return "<li><code>" + escapeHtml(edge.name) + "</code> &rarr; " + escapeHtml(other.name) +
      " (" + escapeHtml((edge.columns || []).join(", ")) + " &rarr; " +
      escapeHtml((edge.referenced_columns || []).join(", ")) + ")" + mode + "</li>";
  }

  function detailHtml(node, graph) {
    var byId = nodesById(graph);
    var out = ["<h2>" + escapeHtml(node.name) + "</h2>"];
    var meta = [node.schema, node.package].filter(function (v) { return v; });
    if (meta.length) {
      out.push('<p class="dmt-meta">' + meta.map(escapeHtml).join(" &middot; ") + "</p>");
    }
    if (node.description) {
      out.push('<p class="dmt-description">' + escapeHtml(node.description) + "</p>");
    }
    var cols = node.columns || [];
    if (cols.length) {
      out.push("<table><thead><tr><th>name</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr></thead><tbody>");
      cols.forEach(function (c) {
        var keys = [c.pk ? "PK" : "", c.fk ? "FK" : "", c.unique ? "UQ" : ""].filter(Boolean).join(", ");
        out.push("<tr><td>" + escapeHtml(c.name) + "</td><td>" + escapeHtml(c.type) + "</td><td>" +
          (c.nullable ? "yes" : "no") + "</td><td>" + escapeHtml(keys) + "</td><td>" +
          escapeHtml(c.classification || "") + "</td></tr>");
      });
      out.push("</tbody></table>");
    }
    var refs = graph.edges.filter(function (e) { return e.source === node.id; });
    if (refs.length) {
      out.push("<h3>References</h3><ul>");
      refs.forEach(function (e) { out.push(fkItem(e, byId[e.target] || {name: e.target})); });
      out.push("</ul>");
    }
    var back = graph.edges.filter(function (e) { return e.target === node.id; });
    if (back.length) {
      out.push("<h3>Referenced by</h3><ul>");
      back.forEach(function (e) { out.push(fkItem(e, byId[e.source] || {name: e.source})); });
      out.push("</ul>");
    }
    var models = (node.dbt && node.dbt.models) || [];
    if (models.length) {
      out.push("<h3>dbt models</h3><ul>");
      models.forEach(function (m) { out.push("<li>" + escapeHtml(m) + "</li>"); });
      out.push("</ul>");
    }
    return out.join("");
  }

  function parseHash(hash) {
    var state = {};
    String(hash || "").replace(/^#/, "").split("&").forEach(function (part) {
      if (!part) return;
      var eq = part.indexOf("=");
      var key = eq === -1 ? part : part.slice(0, eq);
      var raw = eq === -1 ? "" : part.slice(eq + 1);
      if (key === "focus" || key === "q") state[key] = decodeURIComponent(raw);
      else if (key === "hops") state.hops = Number(decodeURIComponent(raw));
      else if (key === "path") state.path = raw.split(",").map(decodeURIComponent);
    });
    return state;
  }

  function formatHash(state) {
    var parts = [];
    if (state.focus != null && state.focus !== "") parts.push("focus=" + encodeURIComponent(state.focus));
    if (state.hops != null) parts.push("hops=" + encodeURIComponent(String(state.hops)));
    if (state.q != null && state.q !== "") parts.push("q=" + encodeURIComponent(state.q));
    if (nonEmpty(state.path)) parts.push("path=" + state.path.map(encodeURIComponent).join(","));
    return parts.length ? "#" + parts.join("&") : "";
  }

  function createExplorer(viewer, graph, elements) {
    var doc = globalThis.document;
    var byId = nodesById(graph);
    var state = {focus: null, hops: 1, q: "", path: []};
    var lastSelected = null;
    var shiftDown = false;

    function writeHash() {
      var loc = globalThis.location;
      if (!loc) return;
      loc.hash = formatHash({
        focus: state.focus,
        hops: state.focus ? state.hops : null,
        q: state.q,
        path: state.path
      });
    }

    function runSearch(text) {
      state.q = text;
      var hits = search(graph, text);
      elements.results.innerHTML = hits.map(function (h) {
        var col = h.column ? " <small>" + escapeHtml(h.column) + "</small>" : "";
        return '<li class="dmt-result" data-id="' + escapeHtml(h.id) + '">' +
          escapeHtml(byId[h.id].name) + col + "</li>";
      }).join("");
    }

    function focus(id, hops) {
      if (hops != null) state.hops = hops;
      state.focus = id;
      var ids = neighborhood(graph, [id], state.hops);
      viewer.highlight(ids);
      viewer.fit(ids);
      writeHash();
      return ids;
    }

    function showPath(a, b) {
      state.path = shortestPath(graph, a, b);
      viewer.highlight(state.path);
      writeHash();
      return state.path;
    }

    function showDetail(id) {
      elements.detail.innerHTML = detailHtml(byId[id], graph);
    }

    function clear() {
      state.focus = null;
      state.path = [];
      state.q = "";
      elements.search.value = "";
      elements.results.innerHTML = "";
      viewer.highlight([]);
      writeHash();
    }

    elements.search.addEventListener("input", function () {
      runSearch(elements.search.value);
      writeHash();
    });

    elements.results.addEventListener("click", function (ev) {
      var item = ev.target.closest("[data-id]");
      if (!item) return;
      var id = item.getAttribute("data-id");
      focus(id);
      showDetail(id);
      lastSelected = id;
    });

    viewer.on("select", function (id, ev) {
      var shift = shiftDown || !!(ev && ev.shiftKey);
      if (shift && lastSelected !== null && lastSelected !== id) {
        showPath(lastSelected, id);
        return;
      }
      showDetail(id);
      lastSelected = id;
    });

    function collectTags() {
      var tags = new Set();
      graph.nodes.forEach(function (n) { (n.tags || []).forEach(function (t) { tags.add(t); }); });
      return Array.from(tags).sort(cmp);
    }

    function checkboxGroup(title, key, values) {
      if (!values.length) return "";
      return "<fieldset><legend>" + escapeHtml(title) + "</legend>" + values.map(function (v) {
        return '<label><input type="checkbox" data-filter="' + key + '" value="' +
          escapeHtml(v) + '"> ' + escapeHtml(v) + "</label>";
      }).join("") + "</fieldset>";
    }

    elements.filters.innerHTML =
      checkboxGroup("Schemas", "schemas", graph.schemas || []) +
      checkboxGroup("Tags", "tags", collectTags()) +
      checkboxGroup("Subject areas", "subjectAreas", graph.subject_areas || []) +
      checkboxGroup("Packages", "packages", graph.packages || []) +
      '<label><input type="checkbox" data-filter="changedOnly"> Pending changes only</label>';

    function currentFilters() {
      var f = {schemas: [], tags: [], subjectAreas: [], packages: [], changedOnly: false};
      elements.filters.querySelectorAll("input[data-filter]").forEach(function (input) {
        if (!input.checked) return;
        var key = input.getAttribute("data-filter");
        if (key === "changedOnly") f.changedOnly = true;
        else f[key].push(input.value);
      });
      return f;
    }

    elements.filters.addEventListener("change", function () {
      viewer.setVisible(applyFilters(graph, currentFilters()));
    });

    if (doc) {
      doc.addEventListener("keydown", function (ev) {
        if (ev.key === "Shift") { shiftDown = true; return; }
        if (ev.key === "Escape") { clear(); return; }
        var tag = ev.target && ev.target.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
        if (ev.key === "/") {
          ev.preventDefault();
          elements.search.focus();
        } else if (ev.key === "f") {
          viewer.fit();
        }
      });
      doc.addEventListener("keyup", function (ev) {
        if (ev.key === "Shift") shiftDown = false;
      });
    }

    var loc = globalThis.location;
    if (loc) {
      var initial = parseHash(loc.hash);
      if (initial.hops != null) state.hops = initial.hops;
      if (initial.q) {
        elements.search.value = initial.q;
        runSearch(initial.q);
      }
      if (initial.focus) {
        focus(initial.focus);
        showDetail(initial.focus);
        lastSelected = initial.focus;
      }
      if (nonEmpty(initial.path)) {
        state.path = initial.path;
        viewer.highlight(initial.path);
      }
    }

    return {
      focus: focus,
      showPath: showPath,
      showDetail: showDetail,
      clear: clear,
      search: runSearch,
      getState: function () {
        return {focus: state.focus, hops: state.hops, q: state.q, path: state.path.slice()};
      }
    };
  }

  DMT.query = {
    search: search,
    neighborhood: neighborhood,
    shortestPath: shortestPath,
    applyFilters: applyFilters,
    detailHtml: detailHtml,
    parseHash: parseHash,
    formatHash: formatHash
  };
  DMT.createExplorer = createExplorer;
})();
"""


def script() -> str:
    """Return the explorer JavaScript source."""
    return _SCRIPT
