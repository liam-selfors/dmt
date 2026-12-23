# hotdocs-criterion: sha256:12d2bb9eb7b063df60dae71ed362eea901f916756a54d75377b6ed7a80589c58
"""AC-REV-001: a catalog table becomes one model file <schema>/<name>.yml.

Given a catalog with table core.customer (id bigint not null identity,
email string(320) not null, note string default "'x'" described "n";
primary key pk_customer [id]; description "Customers"), to_model_files
returns key "core/customer.yml" whose YAML loads to the expected document.
"""

import importlib.util
import json
import re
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
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars). No third-party package is imported.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain(text):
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


_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "r": "\r", "0": "\0", " ": " "}


def _scan_quoted(s, p):
    q = s[p]
    j = p + 1
    buf = []
    if q == "'":
        while j < len(s):
            c = s[j]
            if c == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    buf.append("'")
                    j += 2
                    continue
                return "".join(buf), j + 1
            buf.append(c)
            j += 1
        raise ValueError("unterminated single-quoted scalar: " + repr(s))
    while j < len(s):
        c = s[j]
        if c == "\\":
            nxt = s[j + 1]
            if nxt == "u":
                buf.append(chr(int(s[j + 2:j + 6], 16)))
                j += 6
                continue
            if nxt == "x":
                buf.append(chr(int(s[j + 2:j + 4], 16)))
                j += 4
                continue
            buf.append(_ESCAPES.get(nxt, nxt))
            j += 2
            continue
        if c == '"':
            return "".join(buf), j + 1
        buf.append(c)
        j += 1
    raise ValueError("unterminated double-quoted scalar: " + repr(s))


def _skip_ws(s, p):
    while p < len(s) and s[p] in " \t":
        p += 1
    return p


def _flow(s, p, stops):
    p = _skip_ws(s, p)
    c = s[p]
    if c == "[":
        out = []
        p += 1
        while True:
            p = _skip_ws(s, p)
            if s[p] == "]":
                return out, p + 1
            v, p = _flow(s, p, ",]")
            out.append(v)
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
            elif s[p] == "]":
                return out, p + 1
            else:
                raise ValueError("bad flow sequence: " + repr(s))
    if c == "{":
        out = {}
        p += 1
        while True:
            p = _skip_ws(s, p)
            if s[p] == "}":
                return out, p + 1
            k, p = _flow(s, p, ":,}")
            p = _skip_ws(s, p)
            if s[p] == ":":
                v, p = _flow(s, p + 1, ",}")
            else:
                v = None
            out[k] = v
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
            elif s[p] == "}":
                return out, p + 1
            else:
                raise ValueError("bad flow mapping: " + repr(s))
    if c in "'\"":
        return _scan_quoted(s, p)
    j = p
    while j < len(s) and s[j] not in stops:
        j += 1
    return _plain(s[p:j]), j


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{":
        v, _ = _flow(s, 0, "")
        return v
    if s[0] in "'\"":
        v, _ = _scan_quoted(s, 0)
        return v
    idx = s.find(" #")
    if idx != -1:
        s = s[:idx]
    return _plain(s)


def _split_key(t):
    if not t:
        return None
    if t[0] in "'\"":
        try:
            key, end = _scan_quoted(t, 0)
        except (ValueError, IndexError):
            return None
        rest = t[end:]
        if rest == ":" or rest.startswith(": "):
            return key, rest[1:].strip()
        return None
    if t[0] in "[{":
        return None
    idx = t.find(": ")
    if idx != -1:
        return _plain(t[:idx]) if False else t[:idx].strip(), t[idx + 2:].strip()
    if t.endswith(":"):
        return t[:-1].strip(), ""
    return None


def _is_seq(t):
    return t == "-" or t.startswith("- ")


def _strip_comment_only(rest):
    return "" if rest.startswith("#") else rest


def _parse_node(lines, i, ind):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    out = []
    n = len(lines)
    while i < n and lines[i][0] == ind and _is_seq(lines[i][1]):
        t = lines[i][1]
        rest = t[1:].lstrip(" ")
        if not rest:
            if i + 1 < n and lines[i + 1][0] > ind:
                v, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                v = None
                i += 1
        elif _is_seq(rest) or _split_key(rest) is not None:
            newind = ind + len(t) - len(rest)
            lines[i] = [newind, rest]
            v, i = _parse_node(lines, i, newind)
        else:
            v = _scalar(rest)
            i += 1
        out.append(v)
    return out, i


def _parse_map(lines, i, ind):
    out = {}
    n = len(lines)
    while i < n and lines[i][0] == ind and not _is_seq(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            raise ValueError("not a mapping entry: " + repr(lines[i][1]))
        key, rest = split
        rest = _strip_comment_only(rest)
        i += 1
        if rest == "":
            if i < n and (lines[i][0] > ind or (lines[i][0] == ind and _is_seq(lines[i][1]))):
                v, i = _parse_node(lines, i, lines[i][0])
            else:
                v = None
        else:
            v = _scalar(rest)
        out[key] = v
    return out, i


def yaml_load(text):
    lines = []
    for raw in text.splitlines():
        s = raw.rstrip()
        st = s.lstrip(" ")
        if not st or st.startswith("#") or st in ("---", "..."):
            continue
        lines.append([len(s) - len(st), st])
    if not lines:
        return None
    if len(lines) == 1 and _split_key(lines[0][1]) is None and not _is_seq(lines[0][1]):
        return _scalar(lines[0][1])
    value, i = _parse_node(lines, 0, lines[0][0])
    assert i == len(lines), "unparsed YAML from line " + repr(lines[i])
    return value


# ---------------------------------------------------------------------------


def _build_catalog():
    mt = _manifest_types()
    columns = [
        mt.Column(
            name="id", type="bigint", nullable=False, default=None, identity=True,
            description="", classification=None, tags=[], accepted_values=None,
            meta={}, renamed_from=None,
        ),
        mt.Column(
            name="email", type="string(320)", nullable=False, default=None,
            identity=False, description="", classification=None, tags=[],
            accepted_values=None, meta={}, renamed_from=None,
        ),
        mt.Column(
            name="note", type="string", nullable=True, default="'x'",
            identity=False, description="n", classification=None, tags=[],
            accepted_values=None, meta={}, renamed_from=None,
        ),
    ]
    node = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.customer": node},
    )


def test_yaml_reader_self_check():
    assert yaml_load("a: '''x'''\nb:\n- name: id\n  identity: true\nc: [x, \"y\"]\n") == {
        "a": "'x'",
        "b": [{"name": "id", "identity": True}],
        "c": ["x", "y"],
    }


def test_ac_rev_001_table_becomes_model_file():
    catalog = _build_catalog()
    result = reverse_engineer.to_model_files(catalog)

    assert isinstance(result, dict)
    assert "core/customer.yml" in result, sorted(result)
    text = result["core/customer.yml"]
    assert isinstance(text, str)

    loaded = yaml_load(text)
    expected = {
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
    assert loaded == expected, "loaded:\n" + json.dumps(loaded, indent=2) + "\ntext:\n" + text