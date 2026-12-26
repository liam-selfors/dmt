# hotdocs-criterion: sha256:4a536be1389f1e55c32c6ef163106e1a1535aa56d2705185fff397c564369e99
"""AC-REV-001: each catalog table becomes one model file <schema>/<name>.yml,
dumped without line wrapping, and dmt's own audit tables are skipped."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Loading the manifest-types dependency (to build a real Manifest catalog)
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_gen_dir():
    candidates = list(Path(reverse_engineer.__file__).resolve().parents)
    candidates += list(Path(__file__).resolve().parents)
    for p in candidates:
        if p.name == "gen" and (p / "manifest-types").is_dir():
            return p
    for p in candidates:
        if (p / "gen" / "manifest-types").is_dir():
            return p / "gen"
    for p in Path.cwd().resolve().parents:
        if (p / "gen" / "manifest-types").is_dir():
            return p / "gen"
    return Path.cwd() / "gen"


def _manifest_types():
    base = _find_gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Catalog construction
# ---------------------------------------------------------------------------

def _column(name, type_, nullable=True, default=None, identity=False, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, schema, columns, primary_key=None, checks=None, description=""):
    return {
        "unique_id": "table." + schema + "." + name,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _customer_node(checks=None):
    return _node(
        "customer",
        "core",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", default="'x'", description="n"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        checks=checks,
        description="Customers",
    )


def _catalog(mt, nodes):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


# ---------------------------------------------------------------------------
# Minimal YAML-subset reader (no third-party imports)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _single_quoted(s, i):
    # s[i] == "'"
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
    raise ValueError("unterminated single-quoted scalar: " + repr(s))


def _double_quoted(s, i):
    # s[i] == '"'
    j = i + 1
    while j < len(s):
        if s[j] == "\\":
            j += 2
            continue
        if s[j] == '"':
            return json.loads(s[i:j + 1]), j + 1
        j += 1
    raise ValueError("unterminated double-quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i):
    i = _skip_ws(s, i)
    ch = s[i]
    if ch == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return items, i + 1
            v, i = _flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if ch == "{":
        i += 1
        out = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return out, i + 1
            k, i = _flow(s, i)
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping: " + repr(s))
            i += 1
            v, i = _flow(s, i)
            out[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
                continue
            if s[i] == "}":
                return out, i + 1
            raise ValueError("bad flow mapping: " + repr(s))
    if ch == "'":
        return _single_quoted(s, i)
    if ch == '"':
        return _double_quoted(s, i)
    j = i
    while j < len(s):
        c = s[j]
        if c in ",[]{}":
            break
        if c == ":" and (j + 1 >= len(s) or s[j + 1] in " ,]}"):
            break
        j += 1
    return _plain(s[i:j]), j


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{":
        v, _ = _flow(s, 0)
        return v
    if s[0] == "'":
        v, _ = _single_quoted(s, 0)
        return v
    if s[0] == '"':
        v, _ = _double_quoted(s, 0)
        return v
    return _plain(s)


def _is_seq(c):
    return c == "-" or c.startswith("- ")


def _looks_key(s):
    if not s or s[0] in "'\"[{":
        return False
    return ": " in s or s.endswith(":")


def _split_key(c):
    if ": " in c:
        idx = c.index(": ")
        key, val = c[:idx], c[idx + 2:].strip()
    elif c.endswith(":"):
        key, val = c[:-1], ""
    else:
        raise ValueError("not a mapping entry: " + repr(c))
    key = key.strip()
    if key and key[0] in "'\"":
        key = _scalar(key)
    return key, val


class _Reader:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            s = raw.rstrip()
            st = s.strip()
            if not st or st.startswith("#") or st in ("---", "..."):
                continue
            self.lines.append((len(s) - len(s.lstrip(" ")), st))
        self.i = 0

    def block(self):
        ind, c = self.lines[self.i]
        if _is_seq(c):
            return self.seq(ind)
        if _looks_key(c):
            return self.mapping(ind)
        self.i += 1
        return _scalar(c)

    def child(self, indent, allow_same_seq):
        if self.i >= len(self.lines):
            return None
        ind, c = self.lines[self.i]
        if ind > indent:
            return self.block()
        if allow_same_seq and ind == indent and _is_seq(c):
            return self.seq(ind)
        return None

    def seq(self, indent):
        out = []
        while self.i < len(self.lines):
            ind, c = self.lines[self.i]
            if ind != indent or not _is_seq(c):
                break
            rest = c[1:].lstrip()
            if not rest:
                self.i += 1
                out.append(self.child(indent, False))
            elif _is_seq(rest) or _looks_key(rest):
                self.lines[self.i] = (indent + (len(c) - len(rest)), rest)
                out.append(self.block())
            else:
                self.i += 1
                out.append(_scalar(rest))
        return out

    def mapping(self, indent):
        out = {}
        while self.i < len(self.lines):
            ind, c = self.lines[self.i]
            if ind != indent or _is_seq(c):
                break
            key, val = _split_key(c)
            self.i += 1
            if val == "":
                out[key] = self.child(indent, True)
            else:
                out[key] = _scalar(val)
        return out


def load_yaml(text):
    r = _Reader(text)
    if not r.lines:
        return None
    return r.block()


# ---------------------------------------------------------------------------
# The test
# ---------------------------------------------------------------------------

EXPECTED = {
    "version": 1,
    "entities": [
        {
            "name": "customer",
            "schema": "core",
            "description": "Customers",
            "columns": [
                {"name": "id", "type": "bigint", "identity": True},
                {"name": "email", "type": "string(320)", "nullable": False},
                {"name": "note", "type": "string", "default": "'x'", "description": "n"},
            ],
            "primary_key": {"columns": ["id"], "name": "pk_customer"},
        }
    ],
}


def test_ac_rev_001_table_becomes_one_model_file():
    mt = _manifest_types()

    # Then: the result has key core/customer.yml loading to the expected document.
    catalog = _catalog(mt, [_customer_node()])
    result = reverse_engineer.to_model_files(catalog)
    assert isinstance(result, dict)
    assert "core/customer.yml" in result
    text = result["core/customer.yml"]
    assert isinstance(text, str)
    assert load_yaml(text) == EXPECTED

    # And: a long check expression stays on a single line of the file's text.
    expression = "id IN (" + ", ".join(str(n) for n in range(1000, 1030)) + ")"
    assert len(expression) > 150
    check = {"name": "ck_long", "expression": expression, "enforcement": "auto"}
    catalog_ck = _catalog(mt, [_customer_node(checks=[check])])
    result_ck = reverse_engineer.to_model_files(catalog_ck)
    assert "core/customer.yml" in result_ck
    text_ck = result_ck["core/customer.yml"]
    assert any(expression in line for line in text_ck.splitlines()), text_ck

    # And: dmt's own audit tables (matched ignoring case) produce no files.
    audit = _node(
        "dmt_audit",
        "core",
        [_column("invocation_id", "string(36)", nullable=False)],
    )
    lock = _node(
        "DMT_DEPLOY_LOCK",
        "core",
        [_column("lock_name", "string(512)", nullable=False)],
    )
    catalog_audit = _catalog(mt, [_customer_node(), audit, lock])
    result_audit = reverse_engineer.to_model_files(catalog_audit)
    assert sorted(result_audit.keys()) == ["core/customer.yml"]