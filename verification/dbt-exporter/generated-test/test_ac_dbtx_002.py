# hotdocs-criterion: sha256:6d0c73b26591143232596324a276eb5f609e26a5c0b7576a3d058ea25c432a1f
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
    candidates = []
    try:
        here = Path(dbt_exporter.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
        for p in here.parents:
            candidates.append(p / "gen")
    except (AttributeError, TypeError, OSError):
        pass
    try:
        cwd = Path.cwd().resolve()
        candidates.append(cwd / "gen")
        for p in cwd.parents:
            candidates.append(p / "gen")
    except OSError:
        pass
    try:
        test_here = Path(__file__).resolve()
        for p in test_here.parents:
            candidates.append(p / "gen")
    except OSError:
        pass
    for c in candidates:
        if (c / "manifest-types").is_dir() and (c / "dialect-core").is_dir():
            return c
    raise AssertionError("could not locate gen directory with dependencies")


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
# Minimal YAML reader (block mappings/sequences, flow collections, scalars)
# ---------------------------------------------------------------------------

def _scalar(t):
    t = t.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", t):
        return int(t)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", t):
        return float(t)
    return t


def _ws(s, pos):
    while pos < len(s) and s[pos] in " \t\r\n":
        pos += 1
    return pos


def _quoted(s, pos):
    q = s[pos]
    pos += 1
    out = []
    if q == "'":
        while True:
            c = s[pos]
            if c == "'":
                if pos + 1 < len(s) and s[pos + 1] == "'":
                    out.append("'")
                    pos += 2
                    continue
                return "".join(out), pos + 1
            out.append(c)
            pos += 1
    escapes = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "0": "\0", "r": "\r", " ": " "}
    while True:
        c = s[pos]
        if c == "\\":
            nxt = s[pos + 1]
            out.append(escapes.get(nxt, nxt))
            pos += 2
            continue
        if c == '"':
            return "".join(out), pos + 1
        out.append(c)
        pos += 1


def _flow(s, pos, term):
    pos = _ws(s, pos)
    c = s[pos] if pos < len(s) else ""
    if c == "[":
        pos += 1
        items = []
        while True:
            pos = _ws(s, pos)
            if s[pos] == "]":
                return items, pos + 1
            v, pos = _flow(s, pos, ",]")
            items.append(v)
            pos = _ws(s, pos)
            if s[pos] == ",":
                pos += 1
    if c == "{":
        pos += 1
        d = {}
        while True:
            pos = _ws(s, pos)
            if s[pos] == "}":
                return d, pos + 1
            k, pos = _flow(s, pos, ":,}")
            pos = _ws(s, pos)
            v = None
            if s[pos] == ":":
                pos += 1
                v, pos = _flow(s, pos, ",}")
            d[k] = v
            pos = _ws(s, pos)
            if s[pos] == ",":
                pos += 1
    if c and c in "'\"":
        return _quoted(s, pos)
    start = pos
    while pos < len(s) and s[pos] not in term:
        pos += 1
    return _scalar(s[start:pos]), pos


def _complete(text):
    if not text or text[0] not in "[{'\"":
        return True
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote == '"':
            if c == "\\":
                i += 2
                continue
            if c == '"':
                quote = None
        elif quote == "'":
            if c == "'":
                quote = None
        else:
            if c in "'\"":
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        i += 1
    return depth == 0 and quote is None


def _inline(lines, i, val):
    text = val
    j = i + 1
    while not _complete(text) and j < len(lines):
        text = text + " " + lines[j][1]
        j += 1
    if text[0] in "[{'\"":
        v, _ = _flow(text, 0, "")
        return v, j
    return _scalar(text), j


def _is_seq_line(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    if content[0] in "'\"":
        k, pos = _quoted(content, 0)
        pos = _ws(content, pos)
        assert content[pos] == ":", content
        return k, content[pos + 1:].strip()
    m = re.match(r"^(.*?):(\s+|$)(.*)$", content)
    assert m, content
    return m.group(1).strip(), m.group(3).strip()


def _is_key(rest):
    if not rest or rest[0] in "[{":
        return False
    if rest[0] in "'\"":
        try:
            _, pos = _quoted(rest, 0)
        except IndexError:
            return False
        pos = _ws(rest, pos)
        return pos < len(rest) and rest[pos] == ":"
    return re.match(r"^[^\s'\"\[\]{},#][^#]*?:(\s|$)", rest) is not None


def _map(lines, i, indent):
    d = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_line(lines[i][1]):
        key, val = _split_key(lines[i][1])
        if val == "":
            j = i + 1
            if j < len(lines) and (
                lines[j][0] > indent or (lines[j][0] == indent and _is_seq_line(lines[j][1]))
            ):
                v, i = _block(lines, j, lines[j][0])
            else:
                v, i = None, j
        else:
            v, i = _inline(lines, i, val)
        d[key] = v
    return d, i


def _seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_line(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                v, i = _block(lines, i + 1, lines[i + 1][0])
            else:
                v, i = None, i + 1
        elif _is_key(rest):
            off = indent + len(content) - len(rest)
            lines[i] = [off, rest]
            v, i = _map(lines, i, off)
        else:
            v, i = _inline(lines, i, rest)
        items.append(v)
    return items, i


def _block(lines, i, indent):
    if _is_seq_line(lines[i][1]):
        return _seq(lines, i, indent)
    return _map(lines, i, indent)


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        s = raw.rstrip()
        st = s.strip()
        if not st or st.startswith("#") or st in ("---", "..."):
            continue
        lines.append([len(s) - len(s.lstrip(" ")), st])
    if not lines:
        return None
    v, _ = _block(lines, 0, lines[0][0])
    return v


# ---------------------------------------------------------------------------
# Fixture manifest
# ---------------------------------------------------------------------------

def _column(name, type_, nullable, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": accepted_values, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(mt):
    customer = _node(
        "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("status", "string", True, ["new", "paid"]),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    line = _node(
        "line",
        [_column("order_id", "bigint", False), _column("line_no", "integer", False)],
        {"name": "pk_line", "columns": ["order_id", "line_no"], "enforcement": "auto"},
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.line": line,
        },
    }
    return mt.manifest_from_dict(d)


def _by_name(items, name):
    for it in items or []:
        if isinstance(it, dict) and it.get("name") == name:
            return it
    raise AssertionError("no entry named " + repr(name) + " in " + repr(items))


def _core_tables(files):
    assert "sources/core.yml" in files, sorted(files)
    doc = parse_yaml(files["sources/core.yml"])
    src = _by_name(doc["sources"], "core")
    return src["tables"]


def _export(dbt_utils):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _build_manifest(mt)
    dialect = dc.BaseDialect()
    return dbt_exporter.export(manifest, dialect, dbt_utils=dbt_utils)


EXPECTED_CUSTOMER_ID_TESTS = [
    "not_null",
    {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}},
]


def test_column_and_table_tests_with_dbt_utils():
    files = _export(True)
    tables = _core_tables(files)

    orders = _by_name(tables, "orders")
    customer_id = _by_name(orders["columns"], "customer_id")
    assert customer_id.get("data_tests") == EXPECTED_CUSTOMER_ID_TESTS, customer_id

    status = _by_name(orders["columns"], "status")
    av = [t for t in (status.get("data_tests") or []) if isinstance(t, dict) and "accepted_values" in t]
    assert len(av) == 1, status
    assert av[0]["accepted_values"]["arguments"]["values"] == ["new", "paid"]

    line = _by_name(tables, "line")
    table_tests = line.get("data_tests") or []
    assert {
        "dbt_utils.unique_combination_of_columns": {
            "arguments": {"combination_of_columns": ["order_id", "line_no"]}
        }
    } in table_tests, table_tests


def test_without_dbt_utils_line_has_no_table_tests():
    files = _export(False)
    tables = _core_tables(files)
    line = _by_name(tables, "line")
    assert not line.get("data_tests"), line

    orders = _by_name(tables, "orders")
    customer_id = _by_name(orders["columns"], "customer_id")
    assert customer_id.get("data_tests") == EXPECTED_CUSTOMER_ID_TESTS, customer_id