"""Docs site: one self-contained, offline HTML page documenting a model."""

import html
import importlib.util
import json
import os
import sys

_COLUMN_MODES = ("keys", "all", "none")

_PAGE_CSS = """
body{margin:0;font:14px sans-serif;color:#102a43;display:flex;flex-direction:column;height:100vh}
header{padding:8px 16px;background:#243b53;color:#fff}
header h1{margin:0;font-size:18px}
header p{margin:2px 0;font-size:12px}
.dmt-main{display:flex;flex:1;min-height:0}
.dmt-sidebar{width:240px;padding:8px;overflow:auto;border-right:1px solid #d9e2ec}
.dmt-content{flex:1;display:flex;flex-direction:column;min-width:0}
.dmt-tabs{border-bottom:1px solid #d9e2ec}
.dmt-tab-header{border:0;background:none;padding:8px 12px;cursor:pointer}
.dmt-tab-header.active{border-bottom:2px solid #334e68;font-weight:bold}
.dmt-content section{flex:1;overflow:auto;padding:8px}
#dmt-erd{width:100%;height:100%;min-height:400px}
#dmt-detail{width:300px;padding:8px;overflow:auto;border-left:1px solid #d9e2ec}
.dmt-filter-group h3{font-size:13px;margin:8px 0 4px}
.dmt-filter-group label{display:block}
table{border-collapse:collapse}
td,th{border:1px solid #d9e2ec;padding:2px 6px;text-align:left;vertical-align:top}
pre{margin:0;white-space:pre-wrap}
"""


def _e(v):
    return "" if v is None else html.escape(str(v), quote=True)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _dep_dir(slug, repo_root):
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(_tool_root(), "gen", slug)


def _load(slug, module_name, repo_root):
    d = _dep_dir(slug, repo_root)
    path = os.path.join(d, module_name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(d, module_name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _row(cells):
    return "<tr>" + "".join("<td>" + _e(c) + "</td>" for c in cells) + "</tr>"


def _counts(graph):
    nodes = _get(graph, "nodes")
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    edges = len(_get(graph, "edges"))
    return ('<span class="dmt-counts">%d entities, %d sources, %d relationships</span>'
            % (entities, sources, edges))


def _filters(graph, plan):
    tags = sorted({t for n in _get(graph, "nodes") for t in (_get(n, "tags") or [])})
    groups = [
        ("Schema", "schemas", _get(graph, "schemas")),
        ("Subject area", "subjectAreas", _get(graph, "subject_areas")),
        ("Tag", "tags", tags),
        ("Package", "packages", _get(graph, "packages")),
    ]
    parts = []
    for label, key, values in groups:
        parts.append('<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>'
                     % (_e(key), _e(label)))
        for v in values:
            parts.append('<label><input type="checkbox" data-filter="%s" value="%s"> %s</label>'
                         % (_e(key), _e(v), _e(v)))
        parts.append("</div>")
    if plan is not None:
        parts.append('<div class="dmt-filter-group"><label><input type="checkbox" '
                     'data-filter="changedOnly" value="1"> changed only</label></div>')
    return "".join(parts)


def _tabs(plan):
    tabs = [("tab-diagram", "Diagram"), ("tab-dictionary", "Dictionary"),
            ("tab-constraints", "Constraints")]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    parts = []
    for i, (tab_id, label) in enumerate(tabs):
        cls = "dmt-tab-header active" if i == 0 else "dmt-tab-header"
        parts.append('<button class="%s" data-tab="%s">%s</button>'
                     % (cls, _e(tab_id), _e(label)))
    return "".join(parts)


def _dictionary_rows(graph):
    rows = []
    for node in _get(graph, "nodes"):
        for col in _get(node, "columns"):
            keys = [k for k, flag in (("PK", "pk"), ("FK", "fk"), ("UK", "unique"))
                    if _get(col, flag)]
            rows.append(_row([
                _get(node, "id"),
                _get(col, "name"),
                _get(col, "type"),
                "yes" if _get(col, "nullable") else "no",
                " ".join(keys),
                _get(col, "classification"),
                _get(col, "description"),
            ]))
    return "".join(rows)


def _constraint_rows(manifest, plan):
    enforcement = (plan or {}).get("enforcement", {})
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
            items.append((_get(pk, "name"), "primary_key",
                          ", ".join(_get(pk, "columns")), ""))
        for uk in _get(node, "unique_keys"):
            items.append((_get(uk, "name"), "unique",
                          ", ".join(_get(uk, "columns")), ""))
        for fk in _get(node, "foreign_keys"):
            items.append((_get(fk, "name"), "foreign_key",
                          ", ".join(_get(fk, "columns")), _get(fk, "ref_unique_id")))
        for ck in _get(node, "checks"):
            items.append((_get(ck, "name"), "check", _get(ck, "expression"), ""))
        for name, kind, cols, target in items:
            rows.append(_row([uid, name, kind, cols, target, modes.get(name, "-")]))
    return "".join(rows)


def _change_rows(plan):
    rows = []
    for i, step in enumerate(plan.get("steps", []), start=1):
        rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>"
                    % (i, _e(step.get("classification")), _e(step.get("description")),
                       _e(step.get("sql"))))
    return "".join(rows)


def _module_script(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>"


def _page_js():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "page.js")
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def generate(manifest, out_dir, *, plan=None, dbt_links=None, title=None, repo_root=None):
    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    erd_layout = _load("erd-layout", "erd_layout", repo_root)
    render = _load("erd-viewer-render", "erd_viewer_render", repo_root)
    interact = _load("erd-viewer-interact", "erd_viewer_interact", repo_root)

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in _COLUMN_MODES}

    project_name = _get(manifest, "project_name")
    target = _get(manifest, "target_name")
    generated_at = _get(_get(manifest, "metadata"), "generated_at")
    page_title = title or "%s data model" % project_name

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

    parts = [
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n",
        "<title>", _e(page_title), "</title>\n",
        "<style>\n", render.stylesheet(), "\n", _PAGE_CSS, "</style>\n",
        "</head>\n<body>\n",
        "<header><h1>", _e(page_title), "</h1>",
        "<p>", _e(project_name), " · ", _e(target), " · ", _e(generated_at), "</p>",
        _counts(graph), "</header>\n",
        '<div class="dmt-main">\n',
        '<nav class="dmt-sidebar">',
        '<input id="dmt-search" type="search" placeholder="Search">',
        '<ul id="dmt-results"></ul>',
        '<div id="dmt-filters">', _filters(graph, plan), "</div>",
        '<select id="dmt-column-mode">',
        "".join('<option value="%s">%s</option>' % (m, m) for m in _COLUMN_MODES),
        "</select>",
        '<button id="dmt-export">Export SVG</button>',
        "</nav>\n",
        '<div class="dmt-content">',
        '<div class="dmt-tabs">', _tabs(plan), "</div>",
        '<section id="tab-diagram"><div id="dmt-erd"></div></section>',
        '<section id="tab-dictionary" hidden>',
        '<input id="dmt-dictionary-filter" type="search" placeholder="Filter columns">',
        '<table id="dmt-dictionary"><thead><tr><th>entity</th><th>column</th><th>type</th>'
        "<th>nullable</th><th>keys</th><th>classification</th><th>description</th></tr></thead>",
        '<tbody id="dmt-dictionary-body">', _dictionary_rows(graph), "</tbody></table>",
        "</section>",
        '<section id="tab-constraints" hidden>',
        '<table id="dmt-constraints"><thead><tr><th>entity</th><th>constraint</th>'
        "<th>kind</th><th>columns</th><th>target</th><th>mode</th></tr></thead>",
        "<tbody>", _constraint_rows(manifest, plan), "</tbody></table>",
        "</section>",
    ]
    if plan is not None:
        parts.extend([
            '<section id="tab-changes" hidden>',
            '<table id="dmt-changes"><thead><tr><th>index</th><th>classification</th>'
            "<th>description</th><th>SQL</th></tr></thead>",
            '<tbody id="dmt-changes-body">', _change_rows(plan), "</tbody></table>",
            "</section>",
        ])
    parts.extend([
        "</div>\n",
        '<aside id="dmt-detail"></aside>\n',
        "</div>\n",
        '<script type="application/json" id="dmt-data">', embedded, "</script>\n",
        _module_script(render.asset_text()), "\n",
        _module_script(interact.asset_text()), "\n",
        _module_script(_page_js()), "\n",
        "</body>\n</html>\n",
    ])

    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.html")
    graph_path = os.path.join(out_dir, "graph.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write("".join(parts))
    with open(graph_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2))
    return sorted([index_path, graph_path])
