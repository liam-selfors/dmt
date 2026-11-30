"""Docs site: the model's documentation as one self-contained, offline web page."""

import html
import importlib.util
import json
import os
import sys


_PAGE_CSS = """
html, body { margin: 0; height: 100%; }
body { display: flex; flex-direction: column; overflow: hidden;
       font: 14px sans-serif; color: #102a43; background: #ffffff; }
[hidden] { display: none !important; }
.dmt-header { flex: 0 0 auto; padding: 6px 12px; border-bottom: 1px solid #d9e2ec; }
.dmt-header h1 { margin: 0; font-size: 18px; }
.dmt-header p { margin: 2px 0; color: #486581; }
.dmt-main { flex: 1 1 auto; display: flex; min-height: 0; }
.dmt-sidebar { flex: 0 0 240px; box-sizing: border-box; overflow: auto; padding: 8px;
               border-right: 1px solid #d9e2ec; }
.dmt-sidebar input[type=search], .dmt-sidebar select { width: 100%; box-sizing: border-box; }
#dmt-results { list-style: none; margin: 4px 0; padding: 0; }
.dmt-result { padding: 2px 4px; cursor: pointer; }
.dmt-result:hover { background: #f0f4f8; }
.dmt-filter-group h3 { margin: 8px 0 2px; font-size: 13px; }
.dmt-filter-group label { display: block; }
.dmt-content { flex: 1 1 auto; display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.dmt-tabs { flex: 0 0 auto; border-bottom: 1px solid #d9e2ec; }
.dmt-tab-header { border: none; background: none; padding: 6px 12px; cursor: pointer; }
.dmt-tab-header.active { border-bottom: 2px solid #334e68; font-weight: bold; }
.dmt-tab { flex: 1 1 auto; min-height: 0; min-width: 0; overflow: auto; }
#tab-diagram { display: flex; overflow: hidden; }
#dmt-erd { flex: 1 1 auto; min-width: 0; min-height: 300px; }
.dmt-table { border-collapse: collapse; width: 100%; }
.dmt-table th, .dmt-table td { border: 1px solid #d9e2ec; padding: 2px 6px; text-align: left;
                               vertical-align: top; overflow-wrap: anywhere; }
.dmt-table pre { margin: 0; white-space: pre-wrap; }
#dmt-detail { flex: 0 0 300px; box-sizing: border-box; overflow: auto; padding: 8px;
              border-left: 1px solid #d9e2ec; }
#dmt-detail table.dmt-cols { width: 100%; table-layout: fixed; border-collapse: collapse; }
#dmt-detail table.dmt-cols th, #dmt-detail table.dmt-cols td { overflow-wrap: anywhere;
                               border: 1px solid #d9e2ec; padding: 1px 3px; text-align: left; }
"""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _esc(v):
    if v is None:
        return ""
    return html.escape(str(v), quote=True)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, modname, repo_root):
    directory = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(directory, modname, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _row(cells):
    return "<tr>" + "".join("<td>" + _esc(c) + "</td>" for c in cells) + "</tr>"


def _filters_html(graph, nodes, plan):
    tags = sorted({t for n in nodes for t in _get(n, "tags")})
    groups = [
        ("schemas", "Schema", _get(graph, "schemas")),
        ("subjectAreas", "Subject area", _get(graph, "subject_areas")),
        ("tags", "Tag", tags),
        ("packages", "Package", _get(graph, "packages")),
    ]
    parts = []
    for key, label, values in groups:
        parts.append('<div class="dmt-filter-group" data-filter-group="%s"><h3>%s</h3>'
                     % (_esc(key), _esc(label)))
        for v in values:
            parts.append('<label><input type="checkbox" data-filter="%s" value="%s"> %s</label>'
                         % (_esc(key), _esc(v), _esc(v)))
        parts.append("</div>")
    if plan is not None:
        parts.append('<div class="dmt-filter-group"><label><input type="checkbox" '
                     'data-filter="changedOnly" value="1"> changed only</label></div>')
    return "".join(parts)


def _dictionary_rows(nodes):
    rows = []
    for n in nodes:
        for c in _get(n, "columns"):
            keys = " ".join(label for label, flag in (("PK", "pk"), ("FK", "fk"), ("UK", "unique"))
                            if _get(c, flag))
            rows.append(_row([
                _get(n, "id"), _get(c, "name"), _get(c, "type"),
                "yes" if _get(c, "nullable") else "no", keys,
                _get(c, "classification"), _get(c, "description"),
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
            items.append((_get(pk, "name"), "primary_key", ", ".join(_get(pk, "columns")), ""))
        for uk in _get(node, "unique_keys"):
            items.append((_get(uk, "name"), "unique", ", ".join(_get(uk, "columns")), ""))
        for fk in _get(node, "foreign_keys"):
            items.append((_get(fk, "name"), "foreign_key", ", ".join(_get(fk, "columns")),
                          _get(fk, "ref_unique_id")))
        for ck in _get(node, "checks"):
            items.append((_get(ck, "name"), "check", _get(ck, "expression"), ""))
        for name, kind, cols, target in items:
            rows.append(_row([uid, name, kind, cols, target, modes.get(name, "-")]))
    return "".join(rows)


def _changes_rows(plan):
    rows = []
    for i, step in enumerate(plan.get("steps", []), 1):
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>"
                    % (_esc(i), _esc(step.get("classification")),
                       _esc(step.get("description")), _esc(step.get("sql"))))
    return "".join(rows)


def _module_script(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>\n"


def generate(manifest, out_dir, *, plan=None, dbt_links=None, title=None, repo_root=None):
    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    erd_layout = _load("erd-layout", "erd_layout", repo_root)
    viewer_render = _load("erd-viewer-render", "erd_viewer_render", repo_root)
    viewer_interact = _load("erd-viewer-interact", "erd_viewer_interact", repo_root)

    graph = erd_graph.build_graph(manifest, plan=plan, dbt_links=dbt_links)
    layouts = {m: erd_layout.layout(graph, column_mode=m) for m in ("keys", "all", "none")}

    metadata = _get(manifest, "metadata")
    project_name = _get(manifest, "project_name")
    target_name = _get(manifest, "target_name")
    generated_at = _get(metadata, "generated_at")
    page_title = title or "%s data model" % project_name

    project = {
        "name": project_name,
        "target": target_name,
        "adapter_type": _get(manifest, "adapter_type"),
        "generated_at": generated_at,
        "title": page_title,
    }
    data = {"graph": graph, "layouts": layouts, "plan": plan, "project": project}

    nodes = _get(graph, "nodes")
    edges = _get(graph, "edges")
    n_entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    n_sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")

    tabs = [("tab-diagram", "Diagram"), ("tab-dictionary", "Dictionary"),
            ("tab-constraints", "Constraints")]
    if plan is not None:
        tabs.append(("tab-changes", "Changes"))
    tab_headers = "".join(
        '<button class="dmt-tab-header%s" data-tab="%s">%s</button>'
        % (" active" if i == 0 else "", _esc(tid), _esc(label))
        for i, (tid, label) in enumerate(tabs))

    parts = [
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n",
        "<title>%s</title>\n" % _esc(page_title),
        "<style>\n", viewer_render.stylesheet(), "\n", _PAGE_CSS, "</style>\n",
        "</head>\n<body>\n",
        '<header class="dmt-header"><h1>%s</h1>' % _esc(page_title),
        '<p><span class="dmt-project">%s</span> · <span class="dmt-target">%s</span> · '
        '<span class="dmt-generated">%s</span></p>'
        % (_esc(project_name), _esc(target_name), _esc(generated_at)),
        '<span class="dmt-counts">%s entities, %s sources, %s relationships</span>'
        % (_esc(n_entities), _esc(n_sources), _esc(len(edges))),
        "</header>\n",
        '<div class="dmt-main">\n',
        '<nav class="dmt-sidebar">',
        '<input id="dmt-search" type="search" placeholder="Search entities and columns">',
        '<ul id="dmt-results"></ul>',
        '<div id="dmt-filters">', _filters_html(graph, nodes, plan), "</div>",
        '<h3>Columns</h3><select id="dmt-column-mode">'
        '<option value="keys" selected>keys</option>'
        '<option value="all">all</option><option value="none">none</option></select>',
        '<p><button id="dmt-export">Export SVG</button></p>',
        "</nav>\n",
        '<main class="dmt-content">\n',
        '<div class="dmt-tabs">', tab_headers, "</div>\n",
        '<section id="tab-diagram" class="dmt-tab"><div id="dmt-erd"></div></section>\n',
        '<section id="tab-dictionary" class="dmt-tab" hidden>',
        '<input id="dmt-dictionary-filter" type="search" placeholder="Filter columns">',
        '<table class="dmt-table"><thead><tr><th>entity</th><th>column</th><th>type</th>'
        "<th>nullable</th><th>keys</th><th>classification</th><th>description</th></tr></thead>",
        '<tbody id="dmt-dictionary-body">', _dictionary_rows(nodes), "</tbody></table>",
        "</section>\n",
        '<section id="tab-constraints" class="dmt-tab" hidden>',
        '<table id="dmt-constraints" class="dmt-table"><thead><tr><th>entity</th>'
        "<th>constraint</th><th>kind</th><th>columns</th><th>target</th><th>mode</th></tr></thead>",
        "<tbody>", _constraint_rows(manifest, plan), "</tbody></table>",
        "</section>\n",
    ]
    if plan is not None:
        parts += [
            '<section id="tab-changes" class="dmt-tab" hidden>',
            '<table class="dmt-table"><thead><tr><th>index</th><th>classification</th>'
            "<th>description</th><th>SQL</th></tr></thead>",
            '<tbody id="dmt-changes-body">', _changes_rows(plan), "</tbody></table>",
            "</section>\n",
        ]
    parts += [
        "</main>\n",
        '<aside id="dmt-detail"></aside>\n',
        "</div>\n",
        '<script type="application/json" id="dmt-data">',
        json.dumps(data).replace("<", "\\u003c"),
        "</script>\n",
    ]

    page_js_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "page.js")
    with open(page_js_path, encoding="utf-8") as fh:
        page_js = fh.read()
    parts += [
        _module_script(viewer_render.asset_text()),
        _module_script(viewer_interact.asset_text()),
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
