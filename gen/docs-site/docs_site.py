"""Docs site: one self-contained, offline documentation page for a model."""

import html
import importlib.util
import json
import os
import sys

_PAGE_CSS = """
body{margin:0;font:14px sans-serif;color:#102a43;background:#f0f4f8}
header{padding:8px 16px;background:#243b53;color:#fff}
header h1{margin:0;font-size:20px}
.dmt-project{margin:4px 0}
.dmt-layout{display:flex;align-items:stretch}
#dmt-sidebar{width:260px;padding:8px;background:#fff;overflow:auto}
#dmt-main{flex:1;padding:8px;overflow:auto}
#dmt-detail{width:320px;padding:8px;background:#fff;overflow:auto}
#dmt-erd{width:100%;height:70vh;background:#fff}
.dmt-tab-header{padding:4px 12px;border:1px solid #829ab1;background:#d9e2ec;cursor:pointer}
.dmt-tab-header.active{background:#fff}
.dmt-filter-group h3{margin:8px 0 4px;font-size:13px}
.dmt-filter-group label{display:block}
table{border-collapse:collapse}
td,th{border:1px solid #bcccdc;padding:2px 6px;text-align:left;vertical-align:top}
pre{margin:0;white-space:pre-wrap}
.dmt-result{cursor:pointer}
"""

_FILTER_GROUPS = (
    ("Schema", "schemas"),
    ("Subject area", "subjectAreas"),
    ("Tag", "tags"),
    ("Package", "packages"),
)


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _esc(v):
    if v is None:
        return ""
    return html.escape(str(v), quote=True)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _row(cells):
    return "<tr>" + "".join("<td>" + _esc(c) + "</td>" for c in cells) + "</tr>"


def _counts(graph):
    nodes = _get(graph, "nodes")
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    edges = len(_get(graph, "edges"))
    return (
        '<span class="dmt-counts">%d entities, %d sources, %d relationships</span>'
        % (entities, sources, edges)
    )


def _filters(graph, plan):
    tags = sorted({t for n in _get(graph, "nodes") for t in _get(n, "tags")})
    values = {
        "schemas": _get(graph, "schemas"),
        "subjectAreas": _get(graph, "subject_areas"),
        "tags": tags,
        "packages": _get(graph, "packages"),
    }
    parts = []
    for label, key in _FILTER_GROUPS:
        parts.append(
            '<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>'
            % (_esc(key), _esc(label))
        )
        for v in values[key]:
            parts.append(
                '<label><input type="checkbox" data-filter="%s" value="%s"> %s</label>'
                % (_esc(key), _esc(v), _esc(v))
            )
        parts.append("</div>")
    if plan is not None:
        parts.append(
            '<div class="dmt-filter-group"><label><input type="checkbox" '
            'data-filter="changedOnly" value="1"> changed only</label></div>'
        )
    return '<div id="dmt-filters">' + "".join(parts) + "</div>"


def _tabs(plan):
    tabs = [
        ("tab-diagram", "Diagram"),
        ("tab-dictionary", "Dictionary"),
        ("tab-constraints", "Constraints"),
    ]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    out = []
    for i, (tid, label) in enumerate(tabs):
        cls = "dmt-tab-header active" if i == 0 else "dmt-tab-header"
        out.append(
            '<button class="%s" data-tab="%s">%s</button>'
            % (cls, _esc(tid), _esc(label))
        )
    return '<nav class="dmt-tabs">' + "".join(out) + "</nav>"


def _keys(col):
    keys = []
    if _get(col, "pk"):
        keys.append("PK")
    if _get(col, "fk"):
        keys.append("FK")
    if _get(col, "unique"):
        keys.append("UK")
    return " ".join(keys)


def _dictionary_rows(graph):
    rows = []
    for node in _get(graph, "nodes"):
        for col in _get(node, "columns"):
            rows.append(
                _row(
                    [
                        _get(node, "id"),
                        _get(col, "name"),
                        _get(col, "type"),
                        "yes" if _get(col, "nullable") else "no",
                        _keys(col),
                        _get(col, "classification"),
                        _get(col, "description"),
                    ]
                )
            )
    return "".join(rows)


def _constraint_rows(manifest, plan):
    enforcement = plan.get("enforcement", {}) if plan is not None else {}
    nodes = _get(manifest, "nodes")
    rows = []
    for uid in sorted(nodes):
        node = nodes[uid]
        if _get(node, "resource_type") != "entity":
            continue
        modes = enforcement.get(uid, {})
        items = []
        pk = _get(node, "primary_key")
        if pk is not None:
            items.append((pk, "primary_key", ", ".join(_get(pk, "columns")), ""))
        for uk in _get(node, "unique_keys"):
            items.append((uk, "unique", ", ".join(_get(uk, "columns")), ""))
        for fk in _get(node, "foreign_keys"):
            items.append(
                (fk, "foreign_key", ", ".join(_get(fk, "columns")), _get(fk, "ref_unique_id"))
            )
        for ck in _get(node, "checks"):
            items.append((ck, "check", _get(ck, "expression"), ""))
        for obj, kind, cols, target in items:
            name = _get(obj, "name")
            rows.append(_row([uid, name, kind, cols, target, modes.get(name, "-")]))
    return "".join(rows)


def _change_rows(plan):
    rows = []
    for i, step in enumerate(plan.get("steps", []), 1):
        rows.append(
            "<tr><td>%d</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>"
            % (
                i,
                _esc(step.get("classification")),
                _esc(step.get("description")),
                _esc(step.get("sql")),
            )
        )
    return "".join(rows)


def _module_script(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>"


def generate(manifest, out_dir, *, plan=None, dbt_links=None, title=None, repo_root=None):
    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    erd_layout = _load("erd-layout", "erd_layout", repo_root)
    viewer_render = _load("erd-viewer-render", "erd_viewer_render", repo_root)
    viewer_interact = _load("erd-viewer-interact", "erd_viewer_interact", repo_root)

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in ("keys", "all", "none")}

    project_name = _get(manifest, "project_name")
    target = _get(manifest, "target_name")
    generated_at = _get(_get(manifest, "metadata"), "generated_at")
    page_title = title if title is not None else "%s data model" % project_name

    data = {
        "graph": graph,
        "layouts": layouts,
        "plan": plan,
        "project": {
            "name": project_name,
            "target": target,
            "generated_at": generated_at,
            "title": page_title,
        },
    }
    embedded = json.dumps(data).replace("<", "\\u003c")

    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "page.js"),
              encoding="utf-8") as fh:
        page_js = fh.read()

    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<title>" + _esc(page_title) + "</title>",
        "<style>" + viewer_render.stylesheet() + _PAGE_CSS + "</style>",
        "</head><body>",
        "<header><h1>" + _esc(page_title) + "</h1>",
        '<p class="dmt-project">' + _esc(project_name) + " · " + _esc(target)
        + " · " + _esc(generated_at) + "</p>",
        _counts(graph),
        "</header>",
        '<div class="dmt-layout">',
        '<aside id="dmt-sidebar">',
        '<input id="dmt-search" type="search" placeholder="Search">',
        '<ul id="dmt-results"></ul>',
        _filters(graph, plan),
        '<select id="dmt-column-mode"><option value="keys">keys</option>'
        '<option value="all">all</option><option value="none">none</option></select>',
        '<button id="dmt-export">Export SVG</button>',
        "</aside>",
        '<main id="dmt-main">',
        _tabs(plan),
        '<section id="tab-diagram"><div id="dmt-erd"></div></section>',
        '<section id="tab-dictionary" hidden>',
        '<input id="dmt-dictionary-filter" type="search" placeholder="Filter columns">',
        '<table id="dmt-dictionary"><thead><tr><th>entity</th><th>column</th><th>type</th>'
        "<th>nullable</th><th>keys</th><th>classification</th><th>description</th></tr></thead>",
        '<tbody id="dmt-dictionary-body">' + _dictionary_rows(graph) + "</tbody></table>",
        "</section>",
        '<section id="tab-constraints" hidden>',
        '<table id="dmt-constraints"><thead><tr><th>entity</th><th>constraint</th><th>kind</th>'
        "<th>columns</th><th>target</th><th>mode</th></tr></thead>",
        "<tbody>" + _constraint_rows(manifest, plan) + "</tbody></table>",
        "</section>",
    ]
    if plan is not None:
        parts.extend(
            [
                '<section id="tab-changes" hidden>',
                '<table id="dmt-changes"><thead><tr><th>#</th><th>classification</th>'
                "<th>description</th><th>SQL</th></tr></thead>",
                '<tbody id="dmt-changes-body">' + _change_rows(plan) + "</tbody></table>",
                "</section>",
            ]
        )
    parts.extend(
        [
            "</main>",
            '<aside id="dmt-detail"></aside>',
            "</div>",
            '<script type="application/json" id="dmt-data">' + embedded + "</script>",
            _module_script(viewer_render.asset_text()),
            _module_script(viewer_interact.asset_text()),
            _module_script(page_js),
            "</body></html>",
        ]
    )

    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.html")
    graph_path = os.path.join(out_dir, "graph.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts) + "\n")
    with open(graph_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")
    return sorted([index_path, graph_path])
