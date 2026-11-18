# hotdocs-criterion: sha256:38490afe39c1fc57eb9bd9dfc566551c3e2ee82e2bd78e9d726500e57d578f50
import importlib.util
import re
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(path, module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages allowed).
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _resolve_plain(token):
    t = token.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(t):
        return int(t)
    if _FLOAT_RE.match(t):
        return float(t)
    return t


def _read_double_quoted(s, pos):
    # s[pos] == '"'
    out = []
    i = pos + 1
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0", " ": " "}
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt == "x":
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
            if nxt == "u":
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            out.append(nxt)
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    raise ValueError("unterminated double-quoted string: " + s)


def _read_single_quoted(s, pos):
    out = []
    i = pos + 1
    while i < len(s):
        ch = s[i]
        if ch == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    raise ValueError("unterminated single-quoted string: " + s)


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t\n":
        pos += 1
    return pos


def _parse_flow(s, pos, in_key=False):
    pos = _skip_ws(s, pos)
    ch = s[pos] if pos < len(s) else ""
    if ch == "[":
        items = []
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "]":
            return items, pos + 1
        while True:
            value, pos = _parse_flow(s, pos)
            items.append(value)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "]":
                    return items, pos + 1
                continue
            if s[pos] == "]":
                return items, pos + 1
            raise ValueError("bad flow sequence: " + s)
    if ch == "{":
        mapping = {}
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "}":
            return mapping, pos + 1
        while True:
            key, pos = _parse_flow(s, pos, in_key=True)
            pos = _skip_ws(s, pos)
            if s[pos] == ":":
                value, pos = _parse_flow(s, pos + 1)
            else:
                value = None
            mapping[key] = value
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "}":
                    return mapping, pos + 1
                continue
            if s[pos] == "}":
                return mapping, pos + 1
            raise ValueError("bad flow mapping: " + s)
    if ch == '"':
        return _read_double_quoted(s, pos)
    if ch == "'":
        return _read_single_quoted(s, pos)
    start = pos
    while pos < len(s):
        c = s[pos]
        if c in ",]}":
            break
        if c == ":" and (pos + 1 >= len(s) or s[pos + 1] in " ,]}\n"):
            break
        pos += 1
    return _resolve_plain(s[start:pos]), pos


def _parse_inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        value, _ = _parse_flow(t, 0)
        return value
    return _resolve_plain(t)


def _split_key(content):
    """Return (key, rest) when content is a block mapping entry, else None."""
    if content.startswith('"') or content.startswith("'"):
        try:
            if content.startswith('"'):
                key, end = _read_double_quoted(content, 0)
            else:
                key, end = _read_single_quoted(content, 0)
        except ValueError:
            return None
        rest = content[end:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return key, rest[1:].strip()
        return None
    if content[:1] in "[{":
        return None
    idx = content.find(": ")
    if idx >= 0:
        return _resolve_plain(content[:idx]), content[idx + 2:].strip()
    if content.endswith(":"):
        return _resolve_plain(content[:-1]), ""
    return None


class _Lines:
    def __init__(self, text):
        self.items = []
        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped in ("---", "..."):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            self.items.append([indent, raw.strip()])


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _brackets_balanced(text):
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c == '"':
            try:
                _, i = _read_double_quoted(text, i)
            except ValueError:
                return False
            continue
        if c == "'":
            try:
                _, i = _read_single_quoted(text, i)
            except ValueError:
                return False
            continue
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth == 0


def _scalar_with_continuation(lines, i, indent, rest):
    text = rest
    while i < len(lines.items) and lines.items[i][0] > indent:
        if text[:1] in "[{\"'" and _brackets_balanced(text) and _quoted_closed(text):
            break
        text = text + " " + lines.items[i][1]
        i += 1
    return _parse_inline(text), i


def _quoted_closed(text):
    if text.startswith('"'):
        try:
            _read_double_quoted(text, 0)
            return True
        except ValueError:
            return False
    if text.startswith("'"):
        try:
            _read_single_quoted(text, 0)
            return True
        except ValueError:
            return False
    return True


def _parse_block(lines, i, indent):
    if _is_seq(lines.items[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    items = []
    while (
        i < len(lines.items)
        and lines.items[i][0] == indent
        and _is_seq(lines.items[i][1])
    ):
        content = lines.items[i][1]
        rest = content[1:].lstrip(" ")
        if not rest:
            i += 1
            if i < len(lines.items) and lines.items[i][0] > indent:
                value, i = _parse_block(lines, i, lines.items[i][0])
            else:
                value = None
            items.append(value)
            continue
        new_indent = indent + (len(content) - len(rest))
        if _is_seq(rest) or _split_key(rest) is not None:
            lines.items[i] = [new_indent, rest]
            value, i = _parse_block(lines, i, new_indent)
            items.append(value)
            continue
        value, i = _scalar_with_continuation(lines, i + 1, indent, rest)
        items.append(value)
    return items, i


def _parse_map(lines, i, indent):
    mapping = {}
    while (
        i < len(lines.items)
        and lines.items[i][0] == indent
        and not _is_seq(lines.items[i][1])
    ):
        split = _split_key(lines.items[i][1])
        if split is None:
            raise ValueError("cannot parse YAML line: " + lines.items[i][1])
        key, rest = split
        i += 1
        if not rest:
            if i < len(lines.items) and (
                lines.items[i][0] > indent
                or (lines.items[i][0] == indent and _is_seq(lines.items[i][1]))
            ):
                value, i = _parse_block(lines, i, lines.items[i][0])
            else:
                value = None
        else:
            value, i = _scalar_with_continuation(lines, i, indent, rest)
        mapping[key] = value
    return mapping, i


def parse_yaml(text):
    lines = _Lines(text)
    if not lines.items:
        return None
    first = lines.items[0]
    if first[1][:1] in "[{":
        return _parse_inline(" ".join(item[1] for item in lines.items))
    value, i = _parse_block(lines, 0, first[0])
    assert i == len(lines.items), "unparsed YAML remains"
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _column(mt, name, type_text, *, nullable=True, classification=None,
            accepted_values=None):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description="",
        classification=classification,
        tags=[],
        accepted_values=accepted_values,
        meta={},
        renamed_from=None,
    )


def _node(mt, name, *, description, tags, columns, primary_key, unique_keys,
          foreign_keys):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=tags,
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=unique_keys,
        foreign_keys=foreign_keys,
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _build_manifest(mt):
    customer = _node(
        mt,
        "customer",
        description="Customers",
        tags=["crm"],
        columns=[
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "email", "string(320)", nullable=False,
                    classification="pii"),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(
                name="uk_customer_email", columns=["email"], enforcement="auto"
            )
        ],
        foreign_keys=[],
    )
    orders = _node(
        mt,
        "orders",
        description="",
        tags=[],
        columns=[
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "customer_id", "bigint", nullable=False),
            _column(mt, "status", "string", accepted_values=["new", "paid"]),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def test_ac_dbtx_001_sources_core_yml_shape():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    manifest = _build_manifest(mt)
    dialect = dc.BaseDialect()

    files = dbt_exporter.export(manifest, dialect)

    assert "sources/core.yml" in files
    doc = parse_yaml(files["sources/core.yml"])

    assert doc["version"] == 2
    sources = [s for s in doc["sources"] if s["name"] == "core"]
    assert len(sources) == 1
    source = sources[0]
    assert source["schema"] == "core"

    table_names = [t["name"] for t in source["tables"]]
    assert table_names == ["customer", "orders"]

    customer = next(t for t in source["tables"] if t["name"] == "customer")
    assert customer["description"] == "Customers"
    assert customer["tags"] == ["crm"]
    assert customer["meta"]["dmt"]["unique_id"] == "entity.shop.customer"

    columns = {c["name"]: c for c in customer["columns"]}
    assert [c["name"] for c in customer["columns"]] == ["id", "email"]

    id_col = columns["id"]
    assert id_col["data_type"] == "BIGINT"
    assert id_col["data_tests"] == ["not_null", "unique"]

    email_col = columns["email"]
    assert email_col["meta"]["dmt"]["classification"] == "pii"