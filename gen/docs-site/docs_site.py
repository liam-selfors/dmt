"""Docs site: one self-contained, offline documentation page for a model."""

import html
import importlib.util
import json
import os
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _esc(value):
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        search = [os.path.join(base, name)]
        path = os.path.join(base, name, "__init__.py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_PAGE_CSS = """
*,*::before,*::after{box-sizing:border-box}
[hidden]{display:none !important}
html,body{margin:0;height:100%}
body{display:grid;grid-template-columns:260px minmax(0,1fr) 320px;grid-template-rows:auto minmax(0,1fr);grid-template-areas:"header header header" "side main detail";height:100vh;overflow:hidden;font:14px/1.4 system-ui,sans-serif;color:#243b53}
.dmt-header{grid-area:header;padding:8px 16px;border-bottom:1px solid #d9e2ec;background:#f0f4f8;min-width:0}
.dmt-header h1{margin:0;font-size:18px}
.dmt-meta{margin:2px 0 0;font-size:12px;color:#486581}
#dmt-sidebar{grid-area:side;overflow:auto;padding:12px;border-right:1px solid #d9e2ec;min-width:0;min-height:0}
#dmt-sidebar input[type=search],#dmt-column-mode{width:100%}
#dmt-results{list-style:none;margin:8px 0;padding:0}
.dmt-result{cursor:pointer;padding:2px 4px;overflow-wrap:anywhere}
.dmt-result:hover{background:#e6f0ff}
.dmt-filter-group h3{font-size:13px;margin:12px 0 4px}
.dmt-filter-group label{display:block;font-size:12px;overflow-wrap:anywhere}
#dmt-export{margin-top:12px}
#dmt-main{grid-area:main;display:flex;flex-direction:column;min-width:0;min-height:0;overflow:hidden}
.dmt-tabs{display:flex;gap:4px;padding:6px 8px 0;border-bottom:1px solid #d9e2ec;flex:0 0 auto}
.dmt-tab-header{border:1px solid #d9e2ec;border-bottom:none;background:#f0f4f8;padding:4px 12px;cursor:pointer;font:inherit}
.dmt-tab-header.active{background:#fff;font-weight:600}
.dmt-tab-panel{flex:1 1 auto;min-width:0;min-height:0;overflow:auto;padding:8px}
#tab-diagram{display:flex;padding:0;overflow:hidden}
#dmt-erd{flex:1 1 auto;min-width:0;min-height:0;position:relative;overflow:hidden;background:#fff}
#dmt-detail{grid-area:detail;overflow-y:auto;overflow-x:hidden;padding:12px;border-left:1px solid #d9e2ec;min-width:0;min-height:0;overflow-wrap:anywhere}
#dmt-detail table.dmt-cols{width:100%;table-layout:fixed;border-collapse:collapse;font-size:12px}
#dmt-detail table.dmt-cols th,#dmt-detail table.dmt-cols td{overflow-wrap:anywhere;word-break:break-word;text-align:left;padding:2px 4px;border-bottom:1px solid #eee;vertical-align:top}
#dmt-dictionary-filter{margin-bottom:8px;width:320px;max-width:100%}
.dmt-table{border-collapse:collapse;font-size:12px}
.dmt-table th,.dmt-table td{text-align:left;padding:2px 6px;border-bottom:1px solid #eee;vertical-align:top}
.dmt-table pre{margin:0;white-space:pre-wrap}
"""


def _row(cells):
    return "<tr>" + "".join("<td>" + _esc(c) + "</td>" for c in cells) + "</tr>"


def _keys(col):
    flags = (("PK", "pk"), ("FK", "fk"), ("UK", "unique"))
    return " ".join(label for label, key in flags if _get(col, key))


def _filters_html(graph, nodes, plan):
    tags = sorted({t for n in nodes for t in _get(n, "tags")})
    groups = [
        ("Schema", "schemas", _get(graph, "schemas")),
        ("Subject area", "subjectAreas", _get(graph, "subject_areas")),
        ("Tag", "tags", tags),
        ("Package", "packages", _get(graph, "packages")),
    ]
    parts = []
    for label, key, values in groups:
        parts.append(
            '<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>'
            % (_esc(key), _esc(label))
        )
        for v in values:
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
    return "".join(parts)


def _dictionary_rows(nodes):
    rows = []
    for node in nodes:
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
    modes = {} if plan is None else plan.get("enforcement", {})
    mnodes = _get(manifest, "nodes")
    rows = []
    for uid in sorted(mnodes):
        node = mnodes[uid]
        if _get(node, "resource_type") != "entity":
            continue
        node_modes = modes.get(uid, {})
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
        for item, kind, columns, target in items:
            name = _get(item, "name")
            rows.append(
                _row([uid, name, kind, columns, target, node_modes.get(name, "-")])
            )
    return "".join(rows)


def _changes_rows(plan):
    rows = []
    for i, step in enumerate(plan.get("steps", []), start=1):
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
    erd_graph = _load(repo_root, "erd-graph", "erd_graph")
    erd_layout = _load(repo_root, "erd-layout", "erd_layout")
    erd_viewer_render = _load(repo_root, "erd-viewer-render", "erd_viewer_render")
    erd_viewer_interact = _load(repo_root, "erd-viewer-interact", "erd_viewer_interact")

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in ("keys", "all", "none")}

    project_name = _get(manifest, "project_name")
    target_name = _get(manifest, "target_name")
    generated_at = _get(_get(manifest, "metadata"), "generated_at")
    page_title = title or "%s data model" % project_name

    data = {
        "graph": graph,
        "layouts": layouts,
        "plan": plan,
        "project": {
            "name": project_name,
            "target": target_name,
            "adapter_type": _get(manifest, "adapter_type"),
            "generated_at": generated_at,
            "title": page_title,
        },
    }

    nodes = _get(graph, "nodes")
    edges = _get(graph, "edges")
    n_entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    n_sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")

    tabs = [
        ("tab-diagram", "Diagram"),
        ("tab-dictionary", "Dictionary"),
        ("tab-constraints", "Constraints"),
    ]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    tab_headers = "".join(
        '<button class="dmt-tab-header%s" data-tab="%s">%s</button>'
        % (" active" if tid == "tab-diagram" else "", tid, label)
        for tid, label in tabs
    )

    page_js_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "page.js")
    with open(page_js_path, encoding="utf-8") as fh:
        page_js = fh.read()

    embedded = json.dumps(data).replace("<", "\\u003c")

    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<link rel="icon" href="data:,">',
        "<title>%s</title>" % _esc(page_title),
        "<style>\n" + erd_viewer_render.stylesheet() + "\n" + _PAGE_CSS + "</style>",
        "</head><body>",
        '<header class="dmt-header"><h1>%s</h1><p class="dmt-meta">'
        '<span class="dmt-project">%s</span> · <span class="dmt-target">%s</span> · '
        '<span class="dmt-generated">%s</span> · '
        '<span class="dmt-counts">%d entities, %d sources, %d relationships</span></p></header>'
        % (_esc(page_title), _esc(project_name), _esc(target_name), _esc(generated_at),
           n_entities, n_sources, len(edges)),
        '<aside id="dmt-sidebar">',
        '<input id="dmt-search" type="search" placeholder="Search entities and columns" autocomplete="off">',
        '<ul id="dmt-results"></ul>',
        '<div id="dmt-filters">' + _filters_html(graph, nodes, plan) + "</div>",
        '<h3>Columns</h3><select id="dmt-column-mode">'
        '<option value="keys" selected>keys</option><option value="all">all</option>'
        '<option value="none">none</option></select>',
        '<button id="dmt-export">Export SVG</button>',
        "</aside>",
        '<main id="dmt-main"><nav class="dmt-tabs">' + tab_headers + "</nav>",
        '<section id="tab-diagram" class="dmt-tab-panel"><div id="dmt-erd"></div></section>',
        '<section id="tab-dictionary" class="dmt-tab-panel" hidden>'
        '<input id="dmt-dictionary-filter" type="search" placeholder="Filter columns" autocomplete="off">'
        '<table id="dmt-dictionary" class="dmt-table"><thead><tr><th>entity</th><th>column</th>'
        "<th>type</th><th>nullable</th><th>keys</th><th>classification</th><th>description</th>"
        '</tr></thead><tbody id="dmt-dictionary-body">' + _dictionary_rows(nodes)
        + "</tbody></table></section>",
        '<section id="tab-constraints" class="dmt-tab-panel" hidden>'
        '<table id="dmt-constraints" class="dmt-table"><thead><tr><th>entity</th>'
        "<th>constraint</th><th>kind</th><th>columns</th><th>target</th><th>mode</th>"
        "</tr></thead><tbody>" + _constraint_rows(manifest, plan) + "</tbody></table></section>",
    ]
    if plan is not None:
        parts.append(
            '<section id="tab-changes" class="dmt-tab-panel" hidden>'
            '<table id="dmt-changes" class="dmt-table"><thead><tr><th>#</th>'
            "<th>classification</th><th>description</th><th>SQL</th></tr></thead>"
            '<tbody id="dmt-changes-body">' + _changes_rows(plan) + "</tbody></table></section>"
        )
    parts += [
        "</main>",
        '<aside id="dmt-detail"><p class="dmt-sub">Select an entity to see its details.</p></aside>',
        '<script type="application/json" id="dmt-data">' + embedded + "</script>",
        _module_script(erd_viewer_render.asset_text()),
        _module_script(erd_viewer_interact.asset_text()),
        _module_script(page_js),
        "</body></html>",
        "",
    ]

    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.html")
    graph_path = os.path.join(out_dir, "graph.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
    with open(graph_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2))
    return sorted([index_path, graph_path])
