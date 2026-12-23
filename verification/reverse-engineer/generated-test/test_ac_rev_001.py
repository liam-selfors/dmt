# hotdocs-criterion: sha256:49cff46f64852859d936fa954b2d5fd82e12f987be3e8cd77032b8b167cd2aaf
import importlib.util
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py" if (base / "manifest_types.py").is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset parser (block mappings/sequences, flow collections,
# plain/single/double-quoted scalars), enough for the model files produced.
# ---------------------------------------------------------------------------

def _plain_scalar(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        if s.lstrip("+-").isdigit():
            return int(s)
    except ValueError:
        pass
    try:
        if any(c.isdigit() for c in s) and all(c in "0123456789.+-eE" for c in s):
            return float(s)
    except ValueError:
        pass
    return s


def _read_single(s, pos):
    # s[pos] == "'"
    out = []
    i = pos + 1
    while i < len(s):
        c = s[i]
        if c == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated single-quoted scalar: " + s)


_ESC = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "0": "\0", "r": "\r", " ": " "}


def _read_double(s, pos):
    out = []
    i = pos + 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            nxt = s[i + 1]
            if nxt in _ESC:
                out.append(_ESC[nxt])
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
        if c == '"':
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated double-quoted scalar: " + s)


def _skip_ws(s, i):
    while i < len(s) and s[i] == " ":
        i += 1
    return i


def _read_flow(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        items = []
        i = _skip_ws(s, i + 1)
        if s[i] == "]":
            return items, i + 1
        while True:
            v, i = _read_flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + s)
    if c == "{":
        d = {}
        i = _skip_ws(s, i + 1)
        if s[i] == "}":
            return d, i + 1
        while True:
            k, i = _read_flow(s, i)
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping: " + s)
            v, i = _read_flow(s, i + 1)
            d[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                continue
            if s[i] == "}":
                return d, i + 1
            raise ValueError("bad flow mapping: " + s)
    if c == "'":
        return _read_single(s, i)
    if c == '"':
        return _read_double(s, i)
    j = i
    while j < len(s) and s[j] not in ",]}":
        if s[j] == ":" and (j + 1 == len(s) or s[j + 1] == " "):
            break
        j += 1
    return _plain_scalar(s[i:j]), j


def _scalar(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        v, _ = _read_flow(t, 0)
        return v
    if t.startswith("'"):
        v, _ = _read_single(t, 0)
        return v
    if t.startswith('"'):
        v, _ = _read_double(t, 0)
        return v
    if " #" in t:
        t = t.split(" #", 1)[0]
    return _plain_scalar(t)


def _split_key(content):
    """Return (key, rest) when content is a mapping line, else None."""
    if content.startswith("'") or content.startswith('"'):
        reader = _read_single if content[0] == "'" else _read_double
        key, j = reader(content, 0)
        if j < len(content) and content[j] == ":" and (j + 1 == len(content) or content[j + 1] == " "):
            return key, content[j + 1:].strip()
        return None
    if content.startswith("[") or content.startswith("{"):
        return None
    idx = content.find(": ")
    if idx >= 0:
        return content[:idx], content[idx + 2:].strip()
    if content.endswith(":"):
        return content[:-1], ""
    return None


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def yaml_load(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, raw.strip()])
    n = len(lines)

    def parse_node(i, indent):
        if _is_seq(lines[i][1]):
            return parse_seq(i, indent)
        if _split_key(lines[i][1]) is not None:
            return parse_map(i, indent)
        return _scalar(lines[i][1]), i + 1

    def parse_seq(i, indent):
        items = []
        while i < n and lines[i][0] == indent and _is_seq(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].lstrip(" ")
            if rest == "":
                i += 1
                if i < n and lines[i][0] > indent:
                    v, i = parse_node(i, lines[i][0])
                else:
                    v = None
                items.append(v)
                continue
            offset = len(content) - len(rest)
            if _split_key(rest) is not None or _is_seq(rest):
                lines[i] = [indent + offset, rest]
                v, i = parse_node(i, indent + offset)
            else:
                v = _scalar(rest)
                i += 1
            items.append(v)
        return items, i

    def parse_map(i, indent):
        d = {}
        while i < n and lines[i][0] == indent and not _is_seq(lines[i][1]):
            kv = _split_key(lines[i][1])
            if kv is None:
                raise ValueError("expected mapping line: " + lines[i][1])
            key, rest = kv
            i += 1
            if rest != "":
                d[key] = _scalar(rest)
            elif i < n and (lines[i][0] > indent or (lines[i][0] == indent and _is_seq(lines[i][1]))):
                v, i = parse_node(i, lines[i][0])
                d[key] = v
            else:
                d[key] = None
        return d, i

    if n == 0:
        return None
    value, _ = parse_node(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Catalog construction
# ---------------------------------------------------------------------------

def _column(name, type_, nullable=True, default=None, identity=False, description=""):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": default,
        "identity": identity, "description": description, "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _table(schema, name, columns, primary_key=None, description="", checks=None):
    return {
        "unique_id": "table." + schema + "." + name, "resource_type": "table",
        "package": None, "name": name, "database": None, "schema": schema,
        "source_name": None, "description": description, "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": [], "foreign_keys": [],
        "checks": checks or [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": None,
    }


def _customer(checks=None):
    return _table(
        "core", "customer",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", default="'x'", description="n"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        description="Customers",
        checks=checks,
    )


def _catalog(tables):
    mt = _manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {t["unique_id"]: t for t in tables},
    }
    return mt.manifest_from_dict(d)


EXPECTED = {
    "version": 1,
    "entities": [{
        "name": "customer",
        "schema": "core",
        "description": "Customers",
        "columns": [
            {"name": "id", "type": "bigint", "identity": True},
            {"name": "email", "type": "string(320)", "nullable": False},
            {"name": "note", "type": "string", "default": "'x'", "description": "n"},
        ],
        "primary_key": {"columns": ["id"], "name": "pk_customer"},
    }],
}


def test_customer_table_becomes_model_file():
    files = reverse_engineer.to_model_files(_catalog([_customer()]))
    assert "core/customer.yml" in files
    loaded = yaml_load(files["core/customer.yml"])
    assert loaded == EXPECTED


def test_long_check_expression_stays_on_one_line():
    expr = "id IN (" + ", ".join(str(k) for k in range(1000, 1030)) + ")"
    check = {"name": "ck_long", "expression": expr, "enforcement": "auto"}
    files = reverse_engineer.to_model_files(_catalog([_customer(checks=[check])]))
    text = files["core/customer.yml"]
    assert any(expr in line for line in text.splitlines()), text


def test_dmt_own_tables_are_skipped():
    tables = [
        _customer(),
        _table("core", "dmt_audit", [_column("invocation_id", "string(36)", nullable=False)]),
        _table("core", "DMT_DEPLOY_LOCK", [_column("lock_name", "string(512)", nullable=False)]),
    ]
    files = reverse_engineer.to_model_files(_catalog(tables))
    assert sorted(files.keys()) == ["core/customer.yml"]