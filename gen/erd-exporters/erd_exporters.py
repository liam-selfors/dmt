"""ERD exporters: Mermaid, DBML, PlantUML, Graphviz DOT and static SVG."""

import importlib.util
import os
import re
import sys

_FORMATS = ["dbml", "dot", "mermaid", "plantuml", "svg"]

_RIGHT = {
    ("many_to_one", True): "o{",
    ("many_to_one", False): "|{",
    ("one_to_one", True): "o|",
    ("one_to_one", False): "||",
}


def formats():
    return list(_FORMATS)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _xml(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _dbml_note(text):
    return str(text).replace("'", "\\'")


def _puml(text):
    return str(text).replace('"', "")


def _shown(node, column_mode):
    cols = node["columns"]
    if column_mode == "none":
        return []
    if column_mode == "keys":
        return [c for c in cols if c["pk"] or c["fk"] or c["unique"]]
    return list(cols)


def _visible(graph):
    nodes = [n for n in graph["nodes"] if n["change"] != "dropped"]
    by_id = {n["id"]: n for n in nodes}
    edges = [
        e for e in graph["edges"] if e["source"] in by_id and e["target"] in by_id
    ]
    return nodes, edges, by_id


def _right(edge):
    return _RIGHT[(edge["cardinality"], bool(edge["optional"]))]


def _mermaid_type(text):
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).rstrip("_")


def _mermaid(graph, column_mode):
    nodes, edges, by_id = _visible(graph)
    lines = ["erDiagram"]
    for n in nodes:
        lines.append("  %s {" % n["name"])
        for c in _shown(n, column_mode):
            line = "    %s %s" % (_mermaid_type(c["type"]), c["name"])
            if c["pk"]:
                line += " PK"
            if c["fk"]:
                line += " FK"
            if c["unique"]:
                line += " UK"
            lines.append(line)
        lines.append("  }")
    for e in edges:
        lines.append(
            '  %s ||--%s %s : "%s"'
            % (by_id[e["target"]]["name"], _right(e), by_id[e["source"]]["name"], e["name"])
        )
    return "\n".join(lines) + "\n"


def _dbml_cols(cols):
    if len(cols) == 1:
        return cols[0]
    return "(" + ", ".join(cols) + ")"


def _dbml(graph, column_mode):
    nodes, edges, by_id = _visible(graph)
    lines = []
    for i, n in enumerate(nodes):
        if i:
            lines.append("")
        lines.append("Table %s.%s {" % (n["schema"], n["name"]))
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
            lines.append(line)
        if n["description"]:
            lines.append("  Note: '%s'" % _dbml_note(n["description"]))
        lines.append("}")
    for e in edges:
        s = by_id[e["source"]]
        t = by_id[e["target"]]
        lines.append(
            "Ref %s: %s.%s.%s > %s.%s.%s"
            % (
                e["name"],
                s["schema"],
                s["name"],
                _dbml_cols(e["columns"]),
                t["schema"],
                t["name"],
                _dbml_cols(e["referenced_columns"]),
            )
        )
    return "\n".join(lines) + "\n"


def _safe_id(name):
    return re.sub(r"[^0-9A-Za-z_]", "_", str(name))


def _plantuml(graph, column_mode):
    nodes, edges, by_id = _visible(graph)
    lines = ["@startuml", "hide circle"]
    for n in nodes:
        lines.append('entity "%s" as %s {' % (_puml(n["name"]), _safe_id(n["name"])))
        shown = _shown(n, column_mode)
        for c in shown:
            if c["pk"]:
                lines.append("  * %s : %s <<PK>>" % (_puml(c["name"]), _puml(c["type"])))
        lines.append("  --")
        for c in shown:
            if c["pk"]:
                continue
            prefix = "    " if c["nullable"] else "  * "
            line = prefix + "%s : %s" % (_puml(c["name"]), _puml(c["type"]))
            if c["fk"]:
                line += " <<FK>>"
            lines.append(line)
        lines.append("}")
    for e in edges:
        lines.append(
            "%s ||..%s %s"
            % (
                _safe_id(by_id[e["target"]]["name"]),
                _right(e),
                _safe_id(by_id[e["source"]]["name"]),
            )
        )
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def _dot(graph, column_mode):
    nodes, edges, _ = _visible(graph)
    lines = ["digraph erd {", "rankdir=LR; node [shape=plaintext];"]
    for n in nodes:
        label = '<table border="0" cellborder="1" cellspacing="0">'
        label += "<tr><td><b>%s</b></td></tr>" % _xml(n["name"])
        if n["description"]:
            label += "<tr><td><i>%s</i></td></tr>" % _xml(n["description"])
        for c in _shown(n, column_mode):
            label += "<tr><td>%s %s</td></tr>" % (_xml(c["name"]), _xml(c["type"]))
        label += "</table>"
        lines.append('"%s" [label=<%s>];' % (_xml(n["id"]), label))
    for e in edges:
        lines.append(
            '"%s" -> "%s" [label="%s"];'
            % (_xml(e["source"]), _xml(e["target"]), _xml(e["name"]))
        )
    lines.append("}")
    return "\n".join(lines) + "\n"


def _sign(v):
    return (v > 0) - (v < 0)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _load_layout(repo_root):
    candidates = []
    if repo_root is not None:
        candidates.append(os.path.join(repo_root, "gen", "erd-layout"))
    root = _tool_root()
    if root is not None:
        candidates.append(os.path.join(root, "gen", "erd-layout"))
    for d in candidates:
        if os.path.isdir(d):
            flat = os.path.join(d, "erd_layout.py")
            if os.path.isfile(flat):
                spec = importlib.util.spec_from_file_location("erd_layout", flat)
            else:
                pkg = os.path.join(d, "erd_layout")
                spec = importlib.util.spec_from_file_location(
                    "erd_layout",
                    os.path.join(pkg, "__init__.py"),
                    submodule_search_locations=[pkg],
                )
            module = importlib.util.module_from_spec(spec)
            sys.modules["erd_layout"] = module
            spec.loader.exec_module(module)
            return module
    raise ImportError("cannot locate dependency erd-layout")


def _svg(graph, column_mode, layout, repo_root):
    if layout is None:
        mod = _load_layout(repo_root)
        layout = mod.layout(graph, column_mode=column_mode)
    nodes, edges, _ = _visible(graph)
    positions = _get(layout, "positions")
    routes = _get(layout, "routes")
    W = int(_get(layout, "width")) + 40
    H = int(_get(layout, "height")) + 40
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
        % (W, H, W, H),
        "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
        ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>",
    ]
    for n in nodes:
        pos = _get(positions, n["id"])
        X = int(_get(pos, "x")) + 20
        Y = int(_get(pos, "y")) + 20
        w = int(_get(pos, "w"))
        h = int(_get(pos, "h"))
        lines.append('<g class="node" data-id="%s">' % _xml(n["id"]))
        if n["description"]:
            lines.append("<title>%s</title>" % _xml(n["description"]))
        lines.append('<rect x="%d" y="%d" width="%d" height="%d"/>' % (X, Y, w, h))
        lines.append('<text x="%d" y="%d">%s</text>' % (X + 8, Y + 20, _xml(n["name"])))
        for i, c in enumerate(_shown(n, column_mode)):
            lines.append(
                '<text x="%d" y="%d">%s %s</text>'
                % (X + 8, Y + 42 + 18 * i, _xml(c["name"]), _xml(c["type"]))
            )
        lines.append("</g>")
    for e in edges:
        pts = [(int(p[0]) + 20, int(p[1]) + 20) for p in _get(routes, e["id"])]
        d = "M %d %d" % pts[0] + "".join(" L %d %d" % p for p in pts[1:])
        lines.append('<path class="edge" data-id="%s" d="%s"/>' % (_xml(e["id"]), d))
        x0, y0 = pts[0]
        dx = _sign(pts[1][0] - x0)
        dy = _sign(pts[1][1] - y0)
        tx = x0 + 12 * dx
        ty = y0 + 12 * dy
        lines.append(
            '<path class="crowsfoot" d="M %d %d L %d %d M %d %d L %d %d M %d %d L %d %d"/>'
            % (
                tx, ty, x0 - 6 * dy, y0 - 6 * dx,
                tx, ty, x0, y0,
                tx, ty, x0 + 6 * dy, y0 + 6 * dx,
            )
        )
        xn, yn = pts[-1]
        bx = _sign(pts[-2][0] - xn)
        by = _sign(pts[-2][1] - yn)
        mx = xn + 8 * bx
        my = yn + 8 * by
        lines.append(
            '<path class="bar" d="M %d %d L %d %d"/>'
            % (mx - 6 * by, my - 6 * bx, mx + 6 * by, my + 6 * bx)
        )
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
    if fmt == "mermaid":
        return _mermaid(graph, column_mode)
    if fmt == "dbml":
        return _dbml(graph, column_mode)
    if fmt == "plantuml":
        return _plantuml(graph, column_mode)
    if fmt == "dot":
        return _dot(graph, column_mode)
    if fmt == "svg":
        return _svg(graph, column_mode, layout, repo_root)
    raise ValueError("unknown format: %r" % (fmt,))
