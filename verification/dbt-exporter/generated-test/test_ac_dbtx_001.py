# hotdocs-criterion: sha256:735a98e16630b0dce52523e89617ec5b82a0b7f9bb84ff71e406a230b5d4c87c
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
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset parser (no third-party packages)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _resolve_plain(text):
    t = text.strip()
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


def _read_double(s, i):
    # s[i] == '"'
    i += 1
    out = []
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            nxt = s[i + 1] if i + 1 < len(s) else ""
            mapping = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "r": "\r", "0": "\0"}
            out.append(mapping.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    raise ValueError("unterminated double-quoted string")


def _read_single(s, i):
    i += 1
    out = []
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
    raise ValueError("unterminated single-quoted string")


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_flow(s, i):
    i = _skip_ws(s, i)
    ch = s[i]
    if ch == "[":
        i += 1
        items = []
        i = _skip_ws(s, i)
        if s[i] == "]":
            return items, i + 1
        while True:
            val, i = _parse_flow(s, i)
            items.append(val)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                i = _skip_ws(s, i)
                if s[i] == "]":
                    return items, i + 1
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + s)
    if ch == "{":
        i += 1
        result = {}
        i = _skip_ws(s, i)
        if s[i] == "}":
            return result, i + 1
        while True:
            i = _skip_ws(s, i)
            if s[i] == '"':
                key, i = _read_double(s, i)
            elif s[i] == "'":
                key, i = _read_single(s, i)
            else:
                start = i
                while i < len(s) and s[i] != ":":
                    i += 1
                key = s[start:i].strip()
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping: " + s)
            i += 1
            val, i = _parse_flow(s, i)
            result[key] = val
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                i = _skip_ws(s, i)
                if s[i] == "}":
                    return result, i + 1
                continue
            if s[i] == "}":
                return result, i + 1
            raise ValueError("bad flow mapping: " + s)
    if ch == '"':
        return _read_double(s, i)
    if ch == "'":
        return _read_single(s, i)
    start = i
    while i < len(s) and s[i] not in ",]}":
        i += 1
    return _resolve_plain(s[start:i]), i


def _parse_inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        val, _ = _parse_flow(t, 0)
        return val
    return _resolve_plain(t)


def _split_key(content):
    if content[0] in "\"'":
        if content[0] == '"':
            key, i = _read_double(content, 0)
        else:
            key, i = _read_single(content, 0)
        i = _skip_ws(content, i)
        if i < len(content) and content[i] == ":":
            return key, content[i + 1:].strip()
        return None
    idx = content.find(": ")
    if idx >= 0:
        return content[:idx].strip(), content[idx + 2:].strip()
    if content.endswith(":"):
        return content[:-1].strip(), ""
    return None


def _is_seq_line(content):
    return content == "-" or content.startswith("- ")


def _parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.strip()])

    def parse_block(i, ind):
        if _is_seq_line(lines[i][1]):
            return parse_seq(i, ind)
        if _split_key(lines[i][1]) is None:
            return _parse_inline(lines[i][1]), i + 1
        return parse_map(i, ind)

    def parse_seq(i, ind):
        items = []
        while i < len(lines) and lines[i][0] == ind and _is_seq_line(lines[i][1]):
            rest = lines[i][1][1:].strip()
            if not rest:
                if i + 1 < len(lines) and lines[i + 1][0] > ind:
                    val, i = parse_block(i + 1, lines[i + 1][0])
                else:
                    val, i = None, i + 1
                items.append(val)
                continue
            if rest[0] not in "[{" and _split_key(rest) is not None:
                offset = len(lines[i][1]) - len(lines[i][1][1:].lstrip(" "))
                lines[i] = [ind + offset, rest]
                val, i = parse_map(i, ind + offset)
                items.append(val)
                continue
            items.append(_parse_inline(rest))
            i += 1
        return items, i

    def parse_map(i, ind):
        result = {}
        while i < len(lines) and lines[i][0] == ind and not _is_seq_line(lines[i][1]):
            split = _split_key(lines[i][1])
            if split is None:
                raise ValueError("cannot parse line: " + lines[i][1])
            key, rest = split
            if rest:
                result[key] = _parse_inline(rest)
                i += 1
                continue
            if i + 1 < len(lines) and (
                lines[i + 1][0] > ind
                or (lines[i + 1][0] == ind and _is_seq_line(lines[i + 1][1]))
            ):
                val, i = parse_block(i + 1, lines[i + 1][0])
                result[key] = val
            else:
                result[key] = None
                i += 1
        return result, i

    if not lines:
        return None
    value, _ = parse_block(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        subject_area=None,
        tags=["crm"],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(
                name="email",
                type="string(320)",
                nullable=False,
                classification="pii",
            ),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_customer_email", columns=["email"], enforcement="auto")],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="status", type="string", nullable=True, accepted_values=["new", "paid"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto"),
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
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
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


def _by_name(items, name):
    matches = [x for x in items if field(x, "name") == name]
    assert len(matches) == 1, "expected exactly one entry named " + repr(name) + " in " + repr(items)
    return matches[0]


def test_ac_dbtx_001_sources_core_yml():
    mt = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(mt)
    dialect = dialect_core.BaseDialect()

    files = dbt_exporter.export(manifest, dialect)

    assert isinstance(files, dict)
    assert "sources/core.yml" in files
    text = files["sources/core.yml"]
    assert isinstance(text, str)

    doc = _parse_yaml(text)
    assert isinstance(doc, dict)
    assert doc.get("version") == 2

    sources = doc["sources"]
    assert isinstance(sources, list)
    source = _by_name(sources, "core")
    assert source["schema"] == "core"
    assert "database" not in source

    tables = source["tables"]
    assert [t["name"] for t in tables] == ["customer", "orders"]

    customer = _by_name(tables, "customer")
    assert customer["description"] == "Customers"
    assert customer["tags"] == ["crm"]
    assert customer["meta"]["dmt"]["unique_id"] == "entity.shop.customer"

    columns = customer["columns"]
    assert [c["name"] for c in columns] == ["id", "email"]

    id_col = _by_name(columns, "id")
    assert id_col["data_type"] == "BIGINT"
    assert id_col["data_tests"] == ["not_null", "unique"]

    email_col = _by_name(columns, "email")
    assert email_col["meta"]["dmt"]["classification"] == "pii"