"""ERD exporters: Mermaid, DBML, PlantUML, Graphviz DOT and static SVG."""

import importlib.util
import os
import re
import sys

_FORMATS = ["dbml", "dot", "mermaid", "plantuml", "svg"]
_DEP_SLUG = "erd-layout"
_DEP_MODULE = "erd_layout"


def formats():
    return list(_FORMATS)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _xml(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _dbml_note(text):
    return str(text).replace("'", "\\'")


def _mermaid_type(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", str(text)).rstrip("_")


def _id_safe(text):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(text))


def _shown(node, column_mode):
    cols = node["columns"]
    if column_mode == "all":
        return list(cols)
    if column_mode == "keys":
        return [c for c in cols if c["pk"] or c["fk"] or c["unique"]]
    return []


def _visible(graph):
    nodes = [n for n in graph["nodes"] if n["change"] != "dropped"]
    by_id = {n["id"]: n for n in nodes}
    edges = [e for e in graph["edges"]
             if e["source"] in by_id and e["target"] in by_id]
    return nodes, edges, by_id


def _ends(edge):
    left = "|o" if edge["optional"] else "||"
    right = "o|" if edge["cardinality"] == "one_to_one" else "o{"
    return left, right


def _mermaid(nodes, edges, by_id, column_mode):
    lines = ["erDiagram"]
    for n in nodes:
        lines.append("  %s {" % n["name"])
        for c in _shown(n, column_mode):
            flags = ""
            if c["pk"]:
                flags += " PK"
            if c["fk"]:
                flags += " FK"
            if c["unique"]:
                flags += " UK"
            lines.append("    %s %s%s" % (_mermaid_type(c["type"]), c["name"], flags))
        lines.append("  }")
    for e in edges:
        left, right = _ends(e)
        lines.append('  %s %s--%s %s : "%s"' % (
            by_id[e["target"]]["name"], left, right,
            by_id[e["source"]]["name"], e["name"]))
    return "\n".join(lines) + "\n"


def _dbml_cols(cols):
    if len(cols) == 1:
        return cols[0]
    return "(" + ", ".join(cols) + ")"


def _dbml(nodes, edges, by_id, column_mode):
    tables = []
    for n in nodes:
        tl = ["Table %s.%s {" % (n["schema"], n["name"])]
        for c in _shown(n, column_mode):
            settings = []
            if c["pk"]:
                settings.append("pk")
            if not c["nullable"]:
                settings.append("not null")
            if c["unique"]:
                settings.append("unique")
            if c["description"]:
                settings.append("note: '%s'" % _dbml_note(c["description"]))
            line = '  %s "%s"' % (c["name"], c["type"])
            if settings:
                line += " [" + ", ".join(settings) + "]"
            tl.append(line)
        if n["description"]:
            tl.append("  Note: '%s'" % _dbml_note(n["description"]))
        tl.append("}")
        tables.append("\n".join(tl))
    lines = ["\n\n".join(tables)] if tables else []
    for e in edges:
        s = by_id[e["source"]]
        t = by_id[e["target"]]
        lines.append("Ref %s: %s.%s.%s > %s.%s.%s" % (
            e["name"], s["schema"], s["name"], _dbml_cols(e["columns"]),
            t["schema"], t["name"], _dbml_cols(e["referenced_columns"])))
    return "\n".join(lines) + "\n"


def _plantuml(nodes, edges, by_id, column_mode):
    lines = ["@startuml", "hide circle"]
    for n in nodes:
        lines.append('entity "%s" as %s {' % (str(n["name"]).replace('"', ""),
                                              _id_safe(n["name"])))
        shown = _shown(n, column_mode)
        for c in shown:
            if c["pk"]:
                lines.append("  * %s : %s <<PK>>" % (c["name"], c["type"]))
        lines.append("  --")
        for c in shown:
            if not c["pk"]:
                prefix = "    " if c["nullable"] else "  * "
                fk = " <<FK>>" if c["fk"] else ""
                lines.append("%s%s : %s%s" % (prefix, c["name"], c["type"], fk))
        lines.append("}")
    for e in edges:
        left, right = _ends(e)
        lines.append("%s %s..%s %s" % (
            _id_safe(by_id[e["target"]]["name"]), left, right,
            _id_safe(by_id[e["source"]]["name"])))
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def _dot(nodes, edges, by_id, column_mode):
    lines = ["digraph erd {", "  rankdir=LR; node [shape=plaintext];"]
    for n in nodes:
        label = '<<table border="0" cellborder="1" cellspacing="0">'
        label += "<tr><td><b>%s</b></td></tr>" % _xml(n["name"])
        if n["description"]:
            label += "<tr><td><i>%s</i></td></tr>" % _xml(n["description"])
        for c in _shown(n, column_mode):
            label += "<tr><td>%s %s</td></tr>" % (_xml(c["name"]), _xml(c["type"]))
        label += "</table>>"
        lines.append('  "%s" [label=%s];' % (n["id"], label))
    for e in edges:
        lines.append('  "%s" -> "%s" [label="%s"];' % (
            e["source"], e["target"], _xml(e["name"])))
    lines.append("}")
    return "\n".join(lines) + "\n"


def _sign(v):
    return (v > 0) - (v < 0)


def _svg(nodes, edges, column_mode, lay):
    w = int(_get(lay, "width")) + 40
    h = int(_get(lay, "height")) + 40
    positions = _get(lay, "positions")
    routes = _get(lay, "routes")
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
        % (w, h, w, h),
        "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
        ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>",
    ]
    for n in nodes:
        p = _get(positions, n["id"])
        x = int(_get(p, "x")) + 20
        y = int(_get(p, "y")) + 20
        lines.append('<g class="node" data-id="%s">' % _xml(n["id"]))
        if n["description"]:
            lines.append("<title>%s</title>" % _xml(n["description"]))
        lines.append('<rect x="%d" y="%d" width="%d" height="%d"/>'
                     % (x, y, int(_get(p, "w")), int(_get(p, "h"))))
        lines.append('<text x="%d" y="%d">%s</text>' % (x + 8, y + 20, _xml(n["name"])))
        for i, c in enumerate(_shown(n, column_mode)):
            lines.append('<text x="%d" y="%d">%s %s</text>'
                         % (x + 8, y + 42 + 18 * i, _xml(c["name"]), _xml(c["type"])))
        lines.append("</g>")
    for e in edges:
        pts = [(int(pt[0]) + 20, int(pt[1]) + 20) for pt in _get(routes, e["id"])]
        d = "M %d %d" % pts[0] + "".join(" L %d %d" % pt for pt in pts[1:])
        lines.append('<path class="edge" data-id="%s" d="%s"/>' % (_xml(e["id"]), d))
        x0, y0 = pts[0]
        dx = _sign(pts[1][0] - x0)
        dy = _sign(pts[1][1] - y0)
        tx = x0 + 12 * dx
        ty = y0 + 12 * dy
        lines.append(
            '<path class="crowsfoot" d="M %d %d L %d %d M %d %d L %d %d M %d %d L %d %d"/>'
            % (tx, ty, x0 - 6 * dy, y0 - 6 * dx, tx, ty, x0, y0,
               tx, ty, x0 + 6 * dy, y0 + 6 * dx))
        xn, yn = pts[-1]
        bx = _sign(pts[-2][0] - xn)
        by = _sign(pts[-2][1] - yn)
        mx = xn + 8 * bx
        my = yn + 8 * by
        lines.append('<path class="bar" d="M %d %d L %d %d"/>'
                     % (mx - 6 * by, my - 6 * bx, mx + 6 * by, my + 6 * bx))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_layout(repo_root):
    dep_dir = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", _DEP_SLUG)
        if os.path.isdir(candidate):
            dep_dir = candidate
    if dep_dir is None:
        tool = _tool_root()
        if tool is not None:
            candidate = os.path.join(tool, "gen", _DEP_SLUG)
            if os.path.isdir(candidate):
                dep_dir = candidate
    if dep_dir is None:
        raise ImportError("cannot locate dependency erd-layout")
    path = os.path.join(dep_dir, _DEP_MODULE + ".py")
    if not os.path.isfile(path):
        path = os.path.join(dep_dir, _DEP_MODULE, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = mod
    spec.loader.exec_module(mod)
    return mod


def export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
    if fmt not in _FORMATS:
        raise ValueError("unknown format: %r" % (fmt,))
    nodes, edges, by_id = _visible(graph)
    if fmt == "mermaid":
        return _mermaid(nodes, edges, by_id, column_mode)
    if fmt == "dbml":
        return _dbml(nodes, edges, by_id, column_mode)
    if fmt == "plantuml":
        return _plantuml(nodes, edges, by_id, column_mode)
    if fmt == "dot":
        return _dot(nodes, edges, by_id, column_mode)
    if layout is None:
        layout = _load_layout(repo_root).layout(graph, column_mode=column_mode)
    return _svg(nodes, edges, column_mode, layout)
