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


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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


def _mermaid_type(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", str(text)).rstrip("_")


def _shown_columns(node, column_mode):
    columns = node.get("columns") or []
    if column_mode == "all":
        return list(columns)
    if column_mode == "keys":
        return [c for c in columns if c.get("pk") or c.get("fk") or c.get("unique")]
    return []


def _visible(graph):
    nodes = graph.get("nodes") or []
    dropped = {n.get("id") for n in nodes if n.get("change") == "dropped"}
    kept_nodes = [n for n in nodes if n.get("change") != "dropped"]
    kept_edges = [
        e
        for e in (graph.get("edges") or [])
        if e.get("source") not in dropped and e.get("target") not in dropped
    ]
    return kept_nodes, kept_edges


def _cardinality(edge):
    optional = bool(edge.get("optional"))
    if edge.get("cardinality") == "one_to_one":
        return "o|" if optional else "||"
    return "o{" if optional else "|{"


def _mermaid(nodes, edges, by_id, column_mode):
    lines = ["erDiagram"]
    for node in nodes:
        lines.append("  %s {" % node.get("name"))
        for col in _shown_columns(node, column_mode):
            line = "    %s %s" % (_mermaid_type(col.get("type")), col.get("name"))
            if col.get("pk"):
                line += " PK"
            if col.get("fk"):
                line += " FK"
            if col.get("unique"):
                line += " UK"
            lines.append(line)
        lines.append("  }")
    for edge in edges:
        lines.append(
            '  %s ||--%s %s : "%s"'
            % (
                by_id[edge.get("target")].get("name"),
                _cardinality(edge),
                by_id[edge.get("source")].get("name"),
                edge.get("name"),
            )
        )
    return lines


def _dbml_cols(cols):
    if len(cols) == 1:
        return cols[0]
    return "(%s)" % ", ".join(cols)


def _dbml(nodes, edges, by_id, column_mode):
    lines = []
    for i, node in enumerate(nodes):
        if i > 0:
            lines.append("")
        lines.append("Table %s.%s {" % (node.get("schema"), node.get("name")))
        for col in _shown_columns(node, column_mode):
            settings = []
            if col.get("pk"):
                settings.append("pk")
            if not col.get("nullable"):
                settings.append("not null")
            if col.get("unique"):
                settings.append("unique")
            if col.get("description"):
                settings.append("note: '%s'" % _dbml_note(col.get("description")))
            line = '  %s "%s"' % (col.get("name"), col.get("type"))
            if settings:
                line += " [%s]" % ", ".join(settings)
            lines.append(line)
        if node.get("description"):
            lines.append("  Note: '%s'" % _dbml_note(node.get("description")))
        lines.append("}")
    for edge in edges:
        src = by_id[edge.get("source")]
        tgt = by_id[edge.get("target")]
        lines.append(
            "Ref %s: %s.%s.%s > %s.%s.%s"
            % (
                edge.get("name"),
                src.get("schema"),
                src.get("name"),
                _dbml_cols(list(edge.get("columns") or [])),
                tgt.get("schema"),
                tgt.get("name"),
                _dbml_cols(list(edge.get("referenced_columns") or [])),
            )
        )
    return lines


def _puml_id(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(name))


def _plantuml(nodes, edges, by_id, column_mode):
    lines = ["@startuml", "hide circle"]
    for node in nodes:
        lines.append(
            'entity "%s" as %s {' % (_puml(node.get("name")), _puml_id(node.get("name")))
        )
        shown = _shown_columns(node, column_mode)
        for col in shown:
            if col.get("pk"):
                lines.append(
                    "  * %s : %s <<PK>>" % (_puml(col.get("name")), _puml(col.get("type")))
                )
        lines.append("  --")
        for col in shown:
            if col.get("pk"):
                continue
            prefix = "    " if col.get("nullable") else "  * "
            line = "%s%s : %s" % (prefix, _puml(col.get("name")), _puml(col.get("type")))
            if col.get("fk"):
                line += " <<FK>>"
            lines.append(line)
        lines.append("}")
    for edge in edges:
        lines.append(
            "%s ||..%s %s"
            % (
                _puml_id(by_id[edge.get("target")].get("name")),
                _cardinality(edge),
                _puml_id(by_id[edge.get("source")].get("name")),
            )
        )
    lines.append("@enduml")
    return lines


def _dot(nodes, edges, by_id, column_mode):
    lines = ["digraph erd {", "rankdir=LR; node [shape=plaintext];"]
    for node in nodes:
        label = '<table border="0" cellborder="1" cellspacing="0">'
        label += "<tr><td><b>%s</b></td></tr>" % _xml(node.get("name"))
        if node.get("description"):
            label += "<tr><td><i>%s</i></td></tr>" % _xml(node.get("description"))
        for col in _shown_columns(node, column_mode):
            label += "<tr><td>%s %s</td></tr>" % (_xml(col.get("name")), _xml(col.get("type")))
        label += "</table>"
        lines.append('"%s" [label=<%s>];' % (node.get("id"), label))
    for edge in edges:
        lines.append(
            '"%s" -> "%s" [label="%s"];'
            % (edge.get("source"), edge.get("target"), _xml(edge.get("name")))
        )
    lines.append("}")
    return lines


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load_layout_module(repo_root):
    candidate = None
    if repo_root is not None:
        path = os.path.join(repo_root, "gen", _DEP_SLUG)
        if os.path.isdir(path):
            candidate = path
    if candidate is None:
        root = _tool_root()
        if root is not None:
            path = os.path.join(root, "gen", _DEP_SLUG)
            if os.path.isdir(path):
                candidate = path
    if candidate is None:
        raise ImportError("cannot locate dependency %s" % _DEP_SLUG)
    package_init = os.path.join(candidate, _DEP_MODULE, "__init__.py")
    if os.path.isfile(package_init):
        spec = importlib.util.spec_from_file_location(
            _DEP_MODULE,
            package_init,
            submodule_search_locations=[os.path.dirname(package_init)],
        )
    else:
        spec = importlib.util.spec_from_file_location(
            _DEP_MODULE, os.path.join(candidate, _DEP_MODULE + ".py")
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _sign(value):
    return (value > 0) - (value < 0)


def _svg(nodes, edges, column_mode, layout):
    positions = _get(layout, "positions")
    routes = _get(layout, "routes")
    width = int(_get(layout, "width")) + 40
    height = int(_get(layout, "height")) + 40
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
        % (width, height, width, height),
        "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
        ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>",
    ]
    for node in nodes:
        pos = _get(positions, node.get("id"))
        x = int(_get(pos, "x")) + 20
        y = int(_get(pos, "y")) + 20
        w = int(_get(pos, "w"))
        h = int(_get(pos, "h"))
        lines.append('<g class="node" data-id="%s">' % _xml(node.get("id")))
        if node.get("description"):
            lines.append("<title>%s</title>" % _xml(node.get("description")))
        lines.append('<rect x="%d" y="%d" width="%d" height="%d"/>' % (x, y, w, h))
        lines.append('<text x="%d" y="%d">%s</text>' % (x + 8, y + 20, _xml(node.get("name"))))
        for i, col in enumerate(_shown_columns(node, column_mode)):
            lines.append(
                '<text x="%d" y="%d">%s %s</text>'
                % (x + 8, y + 42 + 18 * i, _xml(col.get("name")), _xml(col.get("type")))
            )
        lines.append("</g>")
    for edge in edges:
        route = _get(routes, edge.get("id"))
        pts = [(int(p[0]) + 20, int(p[1]) + 20) for p in route]
        d = "M %d %d" % pts[0] + "".join(" L %d %d" % p for p in pts[1:])
        lines.append('<path class="edge" data-id="%s" d="%s"/>' % (_xml(edge.get("id")), d))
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
    return lines


def export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
    if fmt not in _FORMATS:
        raise ValueError("unknown format: %r" % (fmt,))
    nodes, edges = _visible(graph)
    by_id = {n.get("id"): n for n in nodes}
    if fmt == "mermaid":
        lines = _mermaid(nodes, edges, by_id, column_mode)
    elif fmt == "dbml":
        lines = _dbml(nodes, edges, by_id, column_mode)
    elif fmt == "plantuml":
        lines = _plantuml(nodes, edges, by_id, column_mode)
    elif fmt == "dot":
        lines = _dot(nodes, edges, by_id, column_mode)
    else:
        if layout is None:
            module = _load_layout_module(repo_root)
            layout = module.layout(graph, column_mode=column_mode)
        lines = _svg(nodes, edges, column_mode, layout)
    return "\n".join(lines) + "\n"
