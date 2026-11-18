"""Docs site: one self-contained, offline documentation page for a model."""

import html
import importlib.util
import json
import os
import sys


def _g(obj, key, default=None):
    """Read ``key`` from a dict or an object attribute."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        spec = importlib.util.spec_from_file_location(name, flat)
    else:
        pkg = os.path.join(base, name)
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(pkg, "__init__.py"),
            submodule_search_locations=[pkg])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _esc(v):
    return html.escape("" if v is None else str(v), quote=True)


def _row(cells):
    return "<tr>" + "".join("<td>" + _esc(c) + "</td>" for c in cells) + "</tr>"


_PAGE_CSS = """
body { margin: 0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 14px; color: #222; }
header.dmt-header { padding: 8px 16px; border-bottom: 1px solid #ddd; background: #fafafa; }
header.dmt-header h1 { margin: 0; font-size: 18px; }
.dmt-meta { margin: 2px 0; color: #555; }
.dmt-meta span { margin-right: 12px; }
.dmt-main { display: flex; height: calc(100vh - 80px); }
.dmt-sidebar { width: 260px; overflow: auto; padding: 8px; border-right: 1px solid #ddd; }
.dmt-sidebar input[type=search] { width: 100%; box-sizing: border-box; }
.dmt-filter-group h3 { font-size: 13px; margin: 8px 0 4px; }
.dmt-filter-group label { display: block; }
.dmt-content { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.dmt-tabs { border-bottom: 1px solid #ddd; }
.dmt-tab-header { border: none; background: none; padding: 8px 12px; cursor: pointer; }
.dmt-tab-header.active { border-bottom: 2px solid #3366cc; font-weight: bold; }
.dmt-tab { flex: 1; overflow: auto; padding: 8px; }
#dmt-erd { width: 100%; height: 100%; min-height: 400px; }
.dmt-table { border-collapse: collapse; width: 100%; }
.dmt-table th, .dmt-table td { border: 1px solid #ddd; padding: 3px 6px; text-align: left; vertical-align: top; }
.dmt-table pre { margin: 0; white-space: pre-wrap; }
#dmt-detail { width: 320px; overflow: auto; padding: 8px; border-left: 1px solid #ddd; }
"""


_PAGE_SCRIPT = r"""(function () {
  "use strict";
  function esc(v) {
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
  }
  function row(cells) {
    return "<tr>" + cells.map(function (c) { return "<td>" + esc(c) + "</td>"; }).join("") + "</tr>";
  }
  function keysOf(c) {
    const k = [];
    if (c.pk) k.push("PK");
    if (c.fk) k.push("FK");
    if (c.unique) k.push("UK");
    return k.join(" ");
  }
  function renderDictionary(tbody, graph) {
    const rows = [];
    for (const n of graph.nodes) {
      for (const c of n.columns) {
        rows.push(row([n.id, c.name, c.type, c.nullable ? "yes" : "no",
          keysOf(c), c.classification, c.description]));
      }
    }
    tbody.innerHTML = rows.join("");
  }
  function renderConstraints(tbody) {
    for (const tr of tbody.rows) {
      tr.dataset.entity = tr.cells[0].textContent;
    }
  }
  function renderChanges(tbody, plan) {
    tbody.innerHTML = plan.steps.map(function (s, i) {
      return "<tr><td>" + (i + 1) + "</td><td>" + esc(s.classification) + "</td><td>" +
        esc(s.description) + "</td><td><pre>" + esc(s.sql) + "</pre></td></tr>";
    }).join("");
  }
  function filterRows(tbody, text) {
    const q = text.trim().toLowerCase();
    for (const tr of tbody.rows) {
      tr.hidden = q !== "" && tr.textContent.toLowerCase().indexOf(q) < 0;
    }
  }
  document.addEventListener("DOMContentLoaded", function () {
    const data = JSON.parse(document.getElementById("dmt-data").textContent);
    const columnMode = document.getElementById("dmt-column-mode");
    const viewer = DMT.createViewer(document.getElementById("dmt-erd"), data.graph,
      data.layouts[columnMode.value], {});
    DMT.createExplorer(viewer, data.graph, {
      search: document.getElementById("dmt-search"),
      results: document.getElementById("dmt-results"),
      filters: document.getElementById("dmt-filters"),
      detail: document.getElementById("dmt-detail"),
      columnMode: columnMode
    });
    const dictBody = document.getElementById("dmt-dictionary-body");
    renderDictionary(dictBody, data.graph);
    renderConstraints(document.querySelector("#dmt-constraints tbody"));
    const changesBody = document.getElementById("dmt-changes-body");
    if (data.plan && changesBody) renderChanges(changesBody, data.plan);
    const dictFilter = document.getElementById("dmt-dictionary-filter");
    dictFilter.addEventListener("input", function () { filterRows(dictBody, dictFilter.value); });
    const headers = document.querySelectorAll(".dmt-tab-header");
    headers.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const tab = btn.dataset.tab;
        headers.forEach(function (b) { b.classList.toggle("active", b === btn); });
        document.querySelectorAll(".dmt-tab").forEach(function (sec) { sec.hidden = sec.id !== tab; });
        if (tab === "tab-diagram") viewer.fit();
      });
    });
    columnMode.addEventListener("change", function () {
      viewer.setLayout(data.layouts[columnMode.value]);
    });
  });
})();
"""


def page_script():
    """Return the docs page's own JavaScript."""
    return _PAGE_SCRIPT


def _filters_html(graph, plan):
    nodes = _g(graph, "nodes")
    tags = sorted({t for n in nodes for t in (_g(n, "tags") or [])})
    groups = [
        ("schemas", "Schema", _g(graph, "schemas")),
        ("subjectAreas", "Subject area", _g(graph, "subject_areas")),
        ("tags", "Tag", tags),
        ("packages", "Package", _g(graph, "packages")),
    ]
    out = ['<div id="dmt-filters">']
    for key, label, values in groups:
        out.append('<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>'
                   % (_esc(key), _esc(label)))
        for v in values:
            out.append('<label><input type="checkbox" data-filter="%s" value="%s"> %s</label>'
                       % (_esc(key), _esc(v), _esc(v)))
        out.append("</div>")
    if plan is not None:
        out.append('<div class="dmt-filter-group"><label><input type="checkbox" '
                   'data-filter="changedOnly" value="1"> changed only</label></div>')
    out.append("</div>")
    return "".join(out)


def _dictionary_rows(graph):
    rows = []
    for n in _g(graph, "nodes"):
        for c in _g(n, "columns"):
            keys = []
            if _g(c, "pk"):
                keys.append("PK")
            if _g(c, "fk"):
                keys.append("FK")
            if _g(c, "unique"):
                keys.append("UK")
            rows.append(_row([
                _g(n, "id"), _g(c, "name"), _g(c, "type"),
                "yes" if _g(c, "nullable") else "no", " ".join(keys),
                _g(c, "classification"), _g(c, "description"),
            ]))
    return "".join(rows)


def _constraint_rows(manifest, plan):
    enforcement = plan.get("enforcement", {}) if plan is not None else {}
    nodes = _g(manifest, "nodes")
    rows = []
    for uid in sorted(nodes):
        node = nodes[uid]
        if _g(node, "resource_type") != "entity":
            continue
        modes = enforcement.get(uid, {})

        def add(name, kind, cols, target):
            rows.append(_row([uid, name, kind, cols, target, modes.get(name, "-")]))

        pk = _g(node, "primary_key")
        if pk is not None:
            add(_g(pk, "name"), "primary_key", ", ".join(_g(pk, "columns")), "")
        for uk in _g(node, "unique_keys"):
            add(_g(uk, "name"), "unique", ", ".join(_g(uk, "columns")), "")
        for fk in _g(node, "foreign_keys"):
            add(_g(fk, "name"), "foreign_key", ", ".join(_g(fk, "columns")),
                _g(fk, "ref_unique_id"))
        for ck in _g(node, "checks"):
            add(_g(ck, "name"), "check", _g(ck, "expression"), "")
    return "".join(rows)


def _changes_rows(plan):
    rows = []
    for i, step in enumerate(plan.get("steps", []), 1):
        rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>"
                    % (i, _esc(step.get("classification")), _esc(step.get("description")),
                       _esc(step.get("sql"))))
    return "".join(rows)


def generate(manifest, out_dir, *, plan=None, dbt_links=None, title=None, repo_root=None):
    """Write index.html and graph.json under ``out_dir``; return the paths, sorted."""
    erd_graph = _load(repo_root, "erd-graph", "erd_graph")
    erd_layout = _load(repo_root, "erd-layout", "erd_layout")
    render = _load(repo_root, "erd-viewer-render", "erd_viewer_render")
    interact = _load(repo_root, "erd-viewer-interact", "erd_viewer_interact")

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in ("keys", "all", "none")}

    project_name = _g(manifest, "project_name")
    target_name = _g(manifest, "target_name")
    generated_at = _g(_g(manifest, "metadata"), "generated_at")
    page_title = title or "%s data model" % project_name

    data = {
        "graph": graph,
        "layouts": layouts,
        "plan": plan,
        "project": {
            "name": project_name,
            "target": target_name,
            "adapter_type": _g(manifest, "adapter_type"),
            "generated_at": generated_at,
            "title": page_title,
        },
    }

    nodes = _g(graph, "nodes")
    n_entities = sum(1 for n in nodes if _g(n, "resource_type") == "entity")
    n_sources = sum(1 for n in nodes if _g(n, "resource_type") == "source")
    n_edges = len(_g(graph, "edges"))

    tabs = [("tab-diagram", "Diagram"), ("tab-dictionary", "Dictionary"),
            ("tab-constraints", "Constraints")]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    tab_headers = "".join(
        '<button class="dmt-tab-header%s" data-tab="%s">%s</button>'
        % (" active" if tid == "tab-diagram" else "", tid, label)
        for tid, label in tabs)

    changes_section = ""
    if plan is not None:
        changes_section = (
            '<section id="tab-changes" class="dmt-tab" hidden>'
            '<table id="dmt-changes" class="dmt-table"><thead><tr><th>#</th>'
            '<th>Classification</th><th>Description</th><th>SQL</th></tr></thead>'
            '<tbody id="dmt-changes-body">' + _changes_rows(plan) + "</tbody></table></section>")

    embedded = json.dumps(data).replace("<", "\\u003c")

    page = "".join([
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<title>", _esc(page_title), "</title>",
        "<style>", render.stylesheet(), _PAGE_CSS, "</style></head><body>",
        '<header class="dmt-header"><h1>', _esc(page_title), "</h1>",
        '<p class="dmt-meta"><span class="dmt-project">', _esc(project_name),
        '</span><span class="dmt-target">', _esc(target_name),
        '</span><span class="dmt-generated">', _esc(generated_at), "</span></p>",
        '<span class="dmt-counts">%d entities, %d sources, %d relationships</span>'
        % (n_entities, n_sources, n_edges),
        "</header>",
        '<div class="dmt-main"><aside class="dmt-sidebar">',
        '<input type="search" id="dmt-search" placeholder="Search entities and columns">',
        '<ul id="dmt-results"></ul>',
        _filters_html(graph, plan),
        '<label>Columns <select id="dmt-column-mode">',
        '<option value="keys" selected>keys</option>',
        '<option value="all">all</option>',
        '<option value="none">none</option>',
        "</select></label></aside>",
        '<main class="dmt-content"><nav class="dmt-tabs">', tab_headers, "</nav>",
        '<section id="tab-diagram" class="dmt-tab"><div id="dmt-erd"></div></section>',
        '<section id="tab-dictionary" class="dmt-tab" hidden>',
        '<input type="search" id="dmt-dictionary-filter" placeholder="Filter columns">',
        '<table id="dmt-dictionary" class="dmt-table"><thead><tr><th>Entity</th>'
        "<th>Column</th><th>Type</th><th>Nullable</th><th>Keys</th>"
        "<th>Classification</th><th>Description</th></tr></thead>",
        '<tbody id="dmt-dictionary-body">', _dictionary_rows(graph), "</tbody></table></section>",
        '<section id="tab-constraints" class="dmt-tab" hidden>',
        '<table id="dmt-constraints" class="dmt-table"><thead><tr><th>Entity</th>'
        "<th>Constraint</th><th>Kind</th><th>Columns</th><th>Target</th><th>Mode</th>"
        "</tr></thead><tbody>", _constraint_rows(manifest, plan), "</tbody></table></section>",
        changes_section,
        "</main>",
        '<aside id="dmt-detail"></aside></div>',
        '<script type="application/json" id="dmt-data">', embedded, "</script>",
        "<script>", render.script(), "</script>",
        "<script>", interact.script(), "</script>",
        "<script>", page_script(), "</script>",
        "</body></html>\n",
    ])

    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.html")
    graph_path = os.path.join(out_dir, "graph.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    with open(graph_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2))
    return sorted([index_path, graph_path])
