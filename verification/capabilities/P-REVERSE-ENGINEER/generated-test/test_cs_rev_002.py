# hotdocs-criterion: sha256:07602df51f852a1425254a73a674c841b0e4aa267b521d9590386b4de8f3877f
"""CS-REV-002: `dmt import ddl --dialect postgres` turns CREATE TABLE
statements for customer and orders (with a foreign key) into model files
that declare both entities, with orders declaring a foreign key on
customer_id that references ref('customer').
"""

import os
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


# ---------------------------------------------------------------------------
# Minimal YAML-subset reader (no third-party packages may be imported).
# Supports block mappings, block sequences (indented or indentless),
# flow sequences/mappings and plain/single/double-quoted scalars.
# ---------------------------------------------------------------------------

def _plain(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    return t


def _read_quoted(s, pos):
    q = s[pos]
    pos += 1
    out = []
    while pos < len(s):
        c = s[pos]
        if q == "'":
            if c == "'":
                if pos + 1 < len(s) and s[pos + 1] == "'":
                    out.append("'")
                    pos += 2
                    continue
                return "".join(out), pos + 1
            out.append(c)
            pos += 1
        else:
            if c == "\\" and pos + 1 < len(s):
                nxt = s[pos + 1]
                out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
                pos += 2
                continue
            if c == '"':
                return "".join(out), pos + 1
            out.append(c)
            pos += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t":
        pos += 1
    return pos


def _read_flow_scalar(s, pos, is_key):
    pos = _skip_ws(s, pos)
    if pos < len(s) and s[pos] in "'\"":
        return _read_quoted(s, pos)
    start = pos
    while pos < len(s):
        c = s[pos]
        if c in ",]}":
            break
        if is_key and c == ":" and (pos + 1 == len(s) or s[pos + 1] in " ,]}"):
            break
        pos += 1
    return _plain(s[start:pos]), pos


def _parse_flow(s, pos):
    pos = _skip_ws(s, pos)
    if pos < len(s) and s[pos] == "[":
        pos += 1
        items = []
        while True:
            pos = _skip_ws(s, pos)
            if pos < len(s) and s[pos] == "]":
                return items, pos + 1
            value, pos = _parse_flow(s, pos)
            items.append(value)
            pos = _skip_ws(s, pos)
            if pos < len(s) and s[pos] == ",":
                pos += 1
                continue
            if pos < len(s) and s[pos] == "]":
                return items, pos + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if pos < len(s) and s[pos] == "{":
        pos += 1
        mapping = {}
        while True:
            pos = _skip_ws(s, pos)
            if pos < len(s) and s[pos] == "}":
                return mapping, pos + 1
            key, pos = _read_flow_scalar(s, pos, True)
            pos = _skip_ws(s, pos)
            value = None
            if pos < len(s) and s[pos] == ":":
                pos += 1
                value, pos = _parse_flow(s, pos)
            mapping[key] = value
            pos = _skip_ws(s, pos)
            if pos < len(s) and s[pos] == ",":
                pos += 1
                continue
            if pos < len(s) and s[pos] == "}":
                return mapping, pos + 1
            raise ValueError("bad flow mapping: " + repr(s))
    return _read_flow_scalar(s, pos, False)


def _strip_comment(s):
    in_s = in_d = False
    for i, c in enumerate(s):
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        elif c == "#" and not in_s and not in_d and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s


def _scalar_value(text):
    t = _strip_comment(text).strip()
    if not t:
        return None
    if t[0] in "[{":
        value, _ = _parse_flow(t, 0)
        return value
    if t[0] in "'\"":
        value, _ = _read_quoted(t, 0)
        return value
    return _plain(t)


def _split_key(content):
    in_s = in_d = False
    depth = 0
    for i, c in enumerate(content):
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        elif in_s or in_d:
            continue
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] in " \t"):
            return content[:i], content[i + 1:]
    return None


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            items.append(value)
            continue
        if _is_seq_item(rest) or _split_key(rest) is not None:
            new_indent = indent + (len(content) - len(rest))
            lines[i] = (new_indent, rest)
            value, i = _parse_block(lines, i, new_indent)
            items.append(value)
            continue
        items.append(_scalar_value(rest))
        i += 1
    return items, i


def _parse_map(lines, i, indent):
    mapping = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            raise ValueError("expected a mapping entry: " + repr(lines[i][1]))
        raw_key, raw_value = split
        key = _scalar_value(raw_key)
        if _strip_comment(raw_value).strip():
            mapping[key] = _scalar_value(raw_value)
            i += 1
            continue
        i += 1
        if i < len(lines) and (
            lines[i][0] > indent or (lines[i][0] == indent and _is_seq_item(lines[i][1]))
        ):
            mapping[key], i = _parse_block(lines, i, lines[i][0])
        else:
            mapping[key] = None
    return mapping, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    if not lines:
        return None
    value, i = _parse_block(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML remains at line " + repr(lines[i])
    return value


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _norm_ref(value):
    if not isinstance(value, str):
        return None
    return value.replace(" ", "").replace('"', "'").lower()


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _write_project(project):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )


DDL = (
    "CREATE TABLE customer (\n"
    "    id bigint PRIMARY KEY,\n"
    "    name varchar(100) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id bigint PRIMARY KEY,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (id)\n"
    ");\n"
)


def test_cs_rev_002_ddl_import_declares_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    _write_project(project)
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "shop.sql"
    ddl_file.write_text(DDL, encoding="utf-8")

    rc = interop_task.main(
        [
            "import",
            "ddl",
            "--dialect",
            "postgres",
            str(ddl_file),
            "--out",
            "models/imported",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0, "import ddl failed: rc=" + repr(rc) + "\n" + captured.out + captured.err

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written"
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written under models/imported"

    entities = {}
    for path in files:
        doc = parse_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            continue
        for entity in _as_list(doc.get("entities")):
            if isinstance(entity, dict) and isinstance(entity.get("name"), str):
                entities[entity["name"].lower()] = entity

    assert "customer" in entities, "customer entity not declared; found " + repr(sorted(entities))
    assert "orders" in entities, "orders entity not declared; found " + repr(sorted(entities))

    orders = entities["orders"]
    expected_ref = "ref('customer')"
    found = False

    for column in _as_list(orders.get("columns")):
        if not isinstance(column, dict):
            continue
        if str(column.get("name", "")).lower() != "customer_id":
            continue
        if _norm_ref(column.get("references")) == expected_ref:
            found = True

    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        cols = [str(c).lower() for c in _as_list(fk.get("columns"))]
        if "customer_id" in cols and _norm_ref(fk.get("references")) == expected_ref:
            found = True

    assert found, (
        "orders declares no foreign key on customer_id referencing ref('customer'): "
        + repr(orders)
    )