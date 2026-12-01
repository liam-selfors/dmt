"""Docs site: one self-contained offline page documenting a dmt model."""

import html
import importlib.util
import json
import os
import sys


_PAGE_CSS = """
[hidden] { display: none !important; }
html, body { margin: 0; padding: 0; height: 100%; }
body { font: 14px sans-serif; color: #102a43; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }
.dmt-header { flex: 0 0 auto; padding: 8px 16px; border-bottom: 1px solid #d9e2ec; }
.dmt-header h1 { font-size: 18px; margin: 0 0 4px 0; }
.dmt-header p { margin: 0; font-size: 12px; color: #486581; }
.dmt-main { flex: 1 1 auto; min-height: 0; display: flex; }
.dmt-sidebar { flex: 0 0 260px; box-sizing: border-box; padding: 8px; overflow-y: auto; border-right: 1px solid #d9e2ec; }
.dmt-sidebar input[type=search] { width: 100%; box-sizing: border-box; }
#dmt-results { list-style: none; margin: 4px 0; padding: 0; }
.dmt-result { cursor: pointer; padding: 2px 4px; }
.dmt-result:hover { background: #f0f4f8; }
.dmt-filter-group h3 { font-size: 13px; margin: 8px 0 2px 0; }
.dmt-filter-group label { display: block; font-size: 12px; }
.dmt-center { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; }
.dmt-tab-headers { flex: 0 0 auto; display: flex; gap: 4px; padding: 4px 8px; border-bottom: 1px solid #d9e2ec; }
.dmt-tab-header { border: 1px solid #bcccdc; background: #f0f4f8; padding: 4px 10px; cursor: pointer; }
.dmt-tab-header.active { background: #ffffff; font-weight: bold; }
.dmt-tab { flex: 1 1 auto; min-height: 0; overflow: auto; padding: 8px; box-sizing: border-box; }
#tab-diagram { display: flex; flex-direction: column; overflow: hidden; padding: 0; }
#dmt-erd { flex: 1 1 auto; width: 100%; min-height: 300px; min-width: 400px; box-sizing: border-box; }
.dmt-table { border-collapse: collapse; font-size: 12px; }
.dmt-table th, .dmt-table td { border: 1px solid #d9e2ec; padding: 2px 6px; text-align: left; vertical-align: top; }
.dmt-table pre { margin: 0; white-space: pre-wrap; }
#dmt-detail { flex: 0 0 360px; box-sizing: border-box; padding: 8px; overflow-y: auto; overflow-x: hidden; border-left: 1px solid #d9e2ec; }
#dmt-detail h2 { font-size: 16px; margin: 0 0 4px 0; overflow-wrap: anywhere; }
#dmt-detail table.dmt-cols { width: 100%; table-layout: auto; font-size: 12px; border-collapse: collapse; }
#dmt-detail table.dmt-cols th { white-space: nowrap; text-align: left; padding: 2px 3px; }
#dmt-detail table.dmt-cols td { overflow-wrap: anywhere; padding: 2px 3px; vertical-align: top; }
"""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def _e(v):
    if v is None:
        return ""
    return html.escape(str(v), quote=True)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    locations = [os.path.dirname(path)] if is_pkg else None
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _row(cells):
    return "<tr>" + "".join("<td>" + _e(c) + "</td>" for c in cells) + "</tr>"


def _keys(col):
    parts = []
    if _get(col, "pk"):
        parts.append("PK")
    if _get(col, "fk"):
        parts.append("FK")
    if _get(col, "unique"):
        parts.append("UK")
    return " ".join(parts)


def _filters_html(graph, nodes, plan):
    tags = sorted({t for n in nodes for t in (_get(n, "tags") or [])})
    groups = [
        ("Schema", "schemas", _get(graph, "schemas") or []),
        ("Subject area", "subjectAreas", _get(graph, "subject_areas") or []),
        ("Tag", "tags", tags),
        ("Package", "packages", _get(graph, "packages") or []),
    ]
    out = []
    for label, key, values in groups:
        out.append('<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>' % (_e(key), _e(label)))
        for v in values:
            out.append('<label><input type="checkbox" data-filter="%s" value="%s"> %s</label>' % (_e(key), _e(v), _e(v)))
        out.append("</div>")
    if plan is not None:
        out.append('<div class="dmt-filter-group"><label><input type="checkbox" data-filter="changedOnly" value="1"> changed only</label></div>')
    return "".join(out)


def _dictionary_rows(nodes):
    out = []
    for n in nodes:
        for c in _get(n, "columns") or []:
            out.append(_row([
                _get(n, "id"),
                _get(c, "name"),
                _get(c, "type"),
                "yes" if _get(c, "nullable") else "no",
                _keys(c),
                _get(c, "classification"),
                _get(c, "description"),
            ]))
    return "".join(out)


def _constraint_rows(manifest, plan):
    enforcement = (plan or {}).get("enforcement") or {}
    nodes = _get(manifest, "nodes") or {}
    out = []
    for uid in sorted(nodes):
        node = nodes[uid]
        if _get(node, "resource_type") != "entity":
            continue
        modes = enforcement.get(uid) or {}
        items = []
        pk = _get(node, "primary_key")
        if pk is not None:
            items.append((_get(pk, "name"), "primary_key", ", ".join(_get(pk, "columns") or []), ""))
        for uk in _get(node, "unique_keys") or []:
            items.append((_get(uk, "name"), "unique", ", ".join(_get(uk, "columns") or []), ""))
        for fk in _get(node, "foreign_keys") or []:
            items.append((_get(fk, "name"), "foreign_key", ", ".join(_get(fk, "columns") or []), _get(fk, "ref_unique_id")))
        for ck in _get(node, "checks") or []:
            items.append((_get(ck, "name"), "check", _get(ck, "expression"), ""))
        for name, kind, cols, target in items:
            out.append(_row([uid, name, kind, cols, target, modes.get(name, "-")]))
    return "".join(out)


def _change_rows(plan):
    out = []
    for i, step in enumerate(plan.get("steps") or [], start=1):
        out.append("<tr><td>%d</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>" % (
            i, _e(step.get("classification")), _e(step.get("description")), _e(step.get("sql"))))
    return "".join(out)


def _module_script(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>\n"


def generate(manifest, out_dir, *, plan=None, dbt_links=None, title=None, repo_root=None):
    erd_graph = _load(repo_root, "erd-graph", "erd_graph")
    erd_layout = _load(repo_root, "erd-layout", "erd_layout")
    render = _load(repo_root, "erd-viewer-render", "erd_viewer_render")
    interact = _load(repo_root, "erd-viewer-interact", "erd_viewer_interact")

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in ("keys", "all", "none")}

    project_name = _get(manifest, "project_name")
    target_name = _get(manifest, "target_name")
    generated_at = (_get(manifest, "metadata") or {}).get("generated_at")
    page_title = title or "%s data model" % project_name

    data = {
        "graph": graph,
        "layouts": layouts,
        "plan": plan,
        "project": {
            "name": project_name,
            "target": target_name,
            "generated_at": generated_at,
            "title": page_title,
        },
    }

    nodes = _get(graph, "nodes") or []
    edges = _get(graph, "edges") or []
    n_entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    n_sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")

    tabs = [("tab-diagram", "Diagram"), ("tab-dictionary", "Dictionary"), ("tab-constraints", "Constraints")]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    tab_headers = "".join(
        '<button class="dmt-tab-header%s" data-tab="%s">%s</button>' % (" active" if i == 0 else "", _e(tid), _e(label))
        for i, (tid, label) in enumerate(tabs))

    page_js_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "page.js")
    with open(page_js_path, "r", encoding="utf-8") as fh:
        page_js = fh.read()

    embedded = json.dumps(data).replace("<", "\\u003c")

    parts = [
        "<!DOCTYPE html>\n",
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
        '<link rel="icon" href="data:,">\n',
        "<title>%s</title>\n" % _e(page_title),
        "<style>\n", render.stylesheet(), "\n", _PAGE_CSS, "</style>\n",
        "</head>\n<body>\n",
        '<header class="dmt-header"><h1>%s</h1>' % _e(page_title),
        '<p><span class="dmt-project">%s</span> · <span class="dmt-target">%s</span> · '
        '<span class="dmt-generated">%s</span> · '
        '<span class="dmt-counts">%d entities, %d sources, %d relationships</span></p></header>\n' % (
            _e(project_name), _e(target_name), _e(generated_at), n_entities, n_sources, len(edges)),
        '<div class="dmt-main">\n',
        '<aside class="dmt-sidebar">',
        '<input id="dmt-search" type="search" placeholder="Search entities and columns" autocomplete="off">',
        '<ul id="dmt-results"></ul>',
        '<div id="dmt-filters">', _filters_html(graph, nodes, plan), "</div>",
        '<p><label>Columns <select id="dmt-column-mode">'
        '<option value="keys" selected>keys</option><option value="all">all</option>'
        '<option value="none">none</option></select></label></p>',
        '<button id="dmt-export">Export SVG</button>',
        "</aside>\n",
        '<div class="dmt-center">',
        '<nav class="dmt-tab-headers">', tab_headers, "</nav>\n",
        '<section id="tab-diagram" class="dmt-tab"><div id="dmt-erd"></div></section>\n',
        '<section id="tab-dictionary" class="dmt-tab" hidden>',
        '<input id="dmt-dictionary-filter" type="search" placeholder="Filter columns" autocomplete="off">',
        '<table class="dmt-table" id="dmt-dictionary"><thead><tr><th>entity</th><th>column</th><th>type</th>'
        "<th>nullable</th><th>keys</th><th>classification</th><th>description</th></tr></thead>",
        '<tbody id="dmt-dictionary-body">', _dictionary_rows(nodes), "</tbody></table></section>\n",
        '<section id="tab-constraints" class="dmt-tab" hidden>',
        '<table class="dmt-table" id="dmt-constraints"><thead><tr><th>entity</th><th>constraint</th>'
        "<th>kind</th><th>columns</th><th>target</th><th>mode</th></tr></thead><tbody>",
        _constraint_rows(manifest, plan), "</tbody></table></section>\n",
    ]
    if plan is not None:
        parts += [
            '<section id="tab-changes" class="dmt-tab" hidden>',
            '<table class="dmt-table" id="dmt-changes"><thead><tr><th>#</th><th>classification</th>'
            "<th>description</th><th>SQL</th></tr></thead>",
            '<tbody id="dmt-changes-body">', _change_rows(plan), "</tbody></table></section>\n",
        ]
    parts += [
        "</div>\n",
        '<aside id="dmt-detail"></aside>\n',
        "</div>\n",
        '<script type="application/json" id="dmt-data">', embedded, "</script>\n",
        _module_script(render.asset_text()),
        _module_script(interact.asset_text()),
        _module_script(page_js),
        "</body>\n</html>\n",
    ]

    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.html")
    graph_path = os.path.join(out_dir, "graph.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write("".join(parts))
    with open(graph_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2))
    return sorted([index_path, graph_path])
