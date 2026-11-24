"""ERD exporters: Mermaid, DBML, PlantUML, Graphviz DOT and static SVG."""

import importlib.util
import re
import sys
from pathlib import Path

_FORMATS = ["dbml", "dot", "mermaid", "plantuml", "svg"]

_RIGHT = {
    ("many_to_one", True): "o{",
    ("many_to_one", False): "|{",
    ("one_to_one", True): "o|",
    ("one_to_one", False): "||",
}

_MODULE_NAME = "erd_layout"
_SLUG = "erd-layout"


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


def _safe(text):
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).rstrip("_")


def _ident(text):
    return re.sub(r"[^0-9A-Za-z_]", "_", str(text))


def _shown(node, column_mode):
    cols = node.get("columns") or []
    if column_mode == "all":
        return list(cols)
    if column_mode == "keys":
        return [c for c in cols if c.get("pk") or c.get("fk") or c.get("unique")]
    return []


def _visible(graph):
    nodes = [n for n in graph.get("nodes", []) if n.get("change") != "dropped"]
    ids = {n["id"] for n in nodes}
    edges = [
        e
        for e in graph.get("edges", [])
        if e["source"] in ids and e["target"] in ids
    ]
    by_id = {n["id"]: n for n in nodes}
    return nodes, edges, by_id


def _mermaid(nodes, edges, by_id, column_mode):
    lines = ["erDiagram"]
    for node in nodes:
        lines.append("  %s {" % node["name"])
        for col in _shown(node, column_mode):
            text = "    %s %s" % (_safe(col.get("type", "")), col["name"])
            if col.get("pk"):
                text += " PK"
            if col.get("fk"):
                text += " FK"
            if col.get("unique"):
                text += " UK"
            lines.append(text)
        lines.append("  }")
    for edge in edges:
        right = _RIGHT[(edge.get("cardinality"), bool(edge.get("optional")))]
        lines.append(
            '  %s ||--%s %s : "%s"'
            % (
                by_id[edge["target"]]["name"],
                right,
                by_id[edge["source"]]["name"],
                edge["name"],
            )
        )
    return lines


def _dbml_cols(cols):
    if len(cols) == 1:
        return cols[0]
    return "(%s)" % ", ".join(cols)


def _dbml(nodes, edges, by_id, column_mode):
    lines = []
    for index, node in enumerate(nodes):
        if index:
            lines.append("")
        lines.append("Table %s.%s {" % (node["schema"], node["name"]))
        for col in _shown(node, column_mode):
            settings = []
            if col.get("pk"):
                settings.append("pk")
            if not col.get("nullable"):
                settings.append("not null")
            if col.get("unique"):
                settings.append("unique")
            if col.get("description"):
                settings.append("note: '%s'" % _dbml_note(col["description"]))
            text = '  %s "%s"' % (col["name"], col.get("type", ""))
            if settings:
                text += " [%s]" % ", ".join(settings)
            lines.append(text)
        if node.get("description"):
            lines.append("  Note: '%s'" % _dbml_note(node["description"]))
        lines.append("}")
    for edge in edges:
        src = by_id[edge["source"]]
        tgt = by_id[edge["target"]]
        lines.append(
            "Ref %s: %s.%s.%s > %s.%s.%s"
            % (
                edge["name"],
                src["schema"],
                src["name"],
                _dbml_cols(list(edge["columns"])),
                tgt["schema"],
                tgt["name"],
                _dbml_cols(list(edge["referenced_columns"])),
            )
        )
    return lines


def _plantuml(nodes, edges, by_id, column_mode):
    lines = ["@startuml", "hide circle"]
    for node in nodes:
        lines.append(
            'entity "%s" as %s {' % (_puml(node["name"]), _ident(node["name"]))
        )
        shown = _shown(node, column_mode)
        for col in shown:
            if col.get("pk"):
                lines.append(
                    "  * %s : %s <<PK>>"
                    % (_puml(col["name"]), _puml(col.get("type", "")))
                )
        lines.append("  --")
        for col in shown:
            if col.get("pk"):
                continue
            prefix = "    " if col.get("nullable") else "  * "
            text = "%s%s : %s" % (
                prefix,
                _puml(col["name"]),
                _puml(col.get("type", "")),
            )
            if col.get("fk"):
                text += " <<FK>>"
            lines.append(text)
        lines.append("}")
    for edge in edges:
        right = _RIGHT[(edge.get("cardinality"), bool(edge.get("optional")))]
        lines.append(
            "%s ||..%s %s"
            % (
                _ident(by_id[edge["target"]]["name"]),
                right,
                _ident(by_id[edge["source"]]["name"]),
            )
        )
    lines.append("@enduml")
    return lines


def _dot(nodes, edges, by_id, column_mode):
    lines = ["digraph erd {", "  rankdir=LR; node [shape=plaintext];"]
    for node in nodes:
        label = '<table border="0" cellborder="1" cellspacing="0">'
        label += "<tr><td><b>%s</b></td></tr>" % _xml(node["name"])
        if node.get("description"):
            label += "<tr><td><i>%s</i></td></tr>" % _xml(node["description"])
        for col in _shown(node, column_mode):
            label += "<tr><td>%s %s</td></tr>" % (
                _xml(col["name"]),
                _xml(col.get("type", "")),
            )
        label += "</table>"
        lines.append('  "%s" [label=<%s>];' % (node["id"], label))
    for edge in edges:
        lines.append(
            '  "%s" -> "%s" [label="%s"];'
            % (edge["source"], edge["target"], _xml(edge["name"]))
        )
    lines.append("}")
    return lines


def _sign(value):
    return (value > 0) - (value < 0)


def _svg(nodes, edges, by_id, column_mode, lay):
    width = int(_get(lay, "width")) + 40
    height = int(_get(lay, "height")) + 40
    positions = _get(lay, "positions")
    routes = _get(lay, "routes")
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
        'viewBox="0 0 %d %d">' % (width, height, width, height),
        "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}"
        ".edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>",
    ]
    for node in nodes:
        pos = _get(positions, node["id"])
        x = int(_get(pos, "x")) + 20
        y = int(_get(pos, "y")) + 20
        w = int(_get(pos, "w"))
        h = int(_get(pos, "h"))
        lines.append('<g class="node" data-id="%s">' % _xml(node["id"]))
        if node.get("description"):
            lines.append("<title>%s</title>" % _xml(node["description"]))
        lines.append('<rect x="%d" y="%d" width="%d" height="%d"/>' % (x, y, w, h))
        lines.append('<text x="%d" y="%d">%s</text>' % (x + 8, y + 20, _xml(node["name"])))
        for i, col in enumerate(_shown(node, column_mode)):
            lines.append(
                '<text x="%d" y="%d">%s %s</text>'
                % (x + 8, y + 42 + 18 * i, _xml(col["name"]), _xml(col.get("type", "")))
            )
        lines.append("</g>")
    for edge in edges:
        points = [
            (int(p[0]) + 20, int(p[1]) + 20) for p in _get(routes, edge["id"])
        ]
        d = "M %d %d" % points[0] + "".join(" L %d %d" % p for p in points[1:])
        lines.append('<path class="edge" data-id="%s" d="%s"/>' % (_xml(edge["id"]), d))
        x0, y0 = points[0]
        x1, y1 = points[1]
        dx = _sign(x1 - x0)
        dy = _sign(y1 - y0)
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
        xn, yn = points[-1]
        xp, yp = points[-2]
        bx = _sign(xp - xn)
        by = _sign(yp - yn)
        mx = xn + 8 * bx
        my = yn + 8 * by
        lines.append(
            '<path class="bar" d="M %d %d L %d %d"/>'
            % (mx - 6 * by, my - 6 * bx, mx + 6 * by, my + 6 * bx)
        )
    lines.append("</svg>")
    return lines


def _tool_root():
    p = Path(__file__).resolve().parent
    while True:
        if p.name == "gen":
            return p.parent
        if p.parent == p:
            return None
        p = p.parent


def _load_from(directory):
    path = directory / (_MODULE_NAME + ".py")
    locations = None
    if not path.exists():
        path = directory / _MODULE_NAME / "__init__.py"
        locations = [str(path.parent)]
    resolved = path.resolve()
    existing = sys.modules.get(_MODULE_NAME)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == resolved:
        return existing
    spec = importlib.util.spec_from_file_location(
        _MODULE_NAME, str(resolved), submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


def _load_layout_module(repo_root):
    candidates = []
    if repo_root is not None:
        candidates.append(Path(repo_root) / "gen" / _SLUG)
    tool = _tool_root()
    if tool is not None:
        candidates.append(tool / "gen" / _SLUG)
    for directory in candidates:
        if directory.is_dir():
            return _load_from(directory)
    raise ImportError("cannot locate dependency erd-layout (gen/erd-layout/)")


def export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
    if fmt not in _FORMATS:
        raise ValueError("unknown format: %r" % (fmt,))
    nodes, edges, by_id = _visible(graph)
    if fmt == "mermaid":
        lines = _mermaid(nodes, edges, by_id, column_mode)
    elif fmt == "dbml":
        lines = _dbml(nodes, edges, by_id, column_mode)
    elif fmt == "plantuml":
        lines = _plantuml(nodes, edges, by_id, column_mode)
    elif fmt == "dot":
        lines = _dot(nodes, edges, by_id, column_mode)
    else:
        lay = layout
        if lay is None:
            module = _load_layout_module(repo_root)
            lay = module.layout(graph, column_mode=column_mode)
        lines = _svg(nodes, edges, by_id, column_mode, lay)
    return "\n".join(lines) + "\n"
