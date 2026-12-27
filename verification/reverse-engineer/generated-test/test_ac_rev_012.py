# hotdocs-criterion: sha256:699cbd74f5a60e05397851252d2031811d935e4ea922570db3ff0c3692c5628c
"""AC-REV-012: value-list checks become accepted_values (R-REV-011)."""

import importlib.util
import re
import sys
from pathlib import Path

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# A small YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars), enough to read a generated model file.
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?$")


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
    if _FLOAT_RE.match(t) and any(ch.isdigit() for ch in t):
        return float(t)
    if t in (".inf", "+.inf", ".Inf"):
        return float("inf")
    if t in ("-.inf", "-.Inf"):
        return float("-inf")
    return t


def _parse_double(s, pos):
    # s[pos] == '"'
    pos += 1
    out = []
    escapes = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "0": "\0",
               "r": "\r", " ": " ", "a": "\a", "b": "\b", "e": "\x1b", "f": "\f",
               "v": "\v", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}
    while pos < len(s):
        ch = s[pos]
        if ch == '"':
            return "".join(out), pos + 1
        if ch == "\\":
            nxt = s[pos + 1] if pos + 1 < len(s) else ""
            if nxt == "x":
                out.append(chr(int(s[pos + 2:pos + 4], 16)))
                pos += 4
                continue
            if nxt == "u":
                out.append(chr(int(s[pos + 2:pos + 6], 16)))
                pos += 6
                continue
            if nxt == "U":
                out.append(chr(int(s[pos + 2:pos + 10], 16)))
                pos += 10
                continue
            if nxt == "\n":
                pos += 2
                while pos < len(s) and s[pos] in " \t":
                    pos += 1
                continue
            out.append(escapes.get(nxt, nxt))
            pos += 2
            continue
        out.append(ch)
        pos += 1
    raise ValueError("unterminated double-quoted string")


def _parse_single(s, pos):
    pos += 1
    out = []
    while pos < len(s):
        ch = s[pos]
        if ch == "'":
            if pos + 1 < len(s) and s[pos + 1] == "'":
                out.append("'")
                pos += 2
                continue
            return "".join(out), pos + 1
        out.append(ch)
        pos += 1
    raise ValueError("unterminated single-quoted string")


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] in " \t\n":
        pos += 1
    return pos


def _parse_flow(s, pos):
    pos = _skip_ws(s, pos)
    ch = s[pos]
    if ch == "[":
        pos += 1
        items = []
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] == "]":
                return items, pos + 1
            val, pos = _parse_flow_item(s, pos)
            items.append(val)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
            elif s[pos] == "]":
                return items, pos + 1
            else:
                raise ValueError("bad flow sequence: " + repr(s))
    if ch == "{":
        pos += 1
        mapping = {}
        while True:
            pos = _skip_ws(s, pos)
            if s[pos] == "}":
                return mapping, pos + 1
            key, pos = _parse_flow_scalar(s, pos, key=True)
            pos = _skip_ws(s, pos)
            if s[pos] == ":":
                pos += 1
                val, pos = _parse_flow_item(s, pos)
            else:
                val = None
            mapping[key] = val
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos += 1
            elif s[pos] == "}":
                return mapping, pos + 1
            else:
                raise ValueError("bad flow mapping: " + repr(s))
    return _parse_flow_scalar(s, pos)


def _parse_flow_item(s, pos):
    pos = _skip_ws(s, pos)
    if s[pos] in "[{":
        return _parse_flow(s, pos)
    return _parse_flow_scalar(s, pos)


def _parse_flow_scalar(s, pos, key=False):
    pos = _skip_ws(s, pos)
    if s[pos] == '"':
        return _parse_double(s, pos)
    if s[pos] == "'":
        return _parse_single(s, pos)
    start = pos
    while pos < len(s):
        ch = s[pos]
        if ch in ",]}":
            break
        if ch == ":" and (pos + 1 >= len(s) or s[pos + 1] in " ,]}\n"):
            break
        pos += 1
    text = s[start:pos].strip()
    if key:
        return text, pos
    return _resolve_plain(text), pos


def _parse_inline(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        val, _ = _parse_flow(t, 0)
        return val
    if t[0] == '"':
        val, _ = _parse_double(t, 0)
        return val
    if t[0] == "'":
        val, _ = _parse_single(t, 0)
        return val
    return _resolve_plain(t)


def _strip_comment(content):
    in_s = in_d = False
    i = 0
    while i < len(content):
        ch = content[i]
        if in_d:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_d = False
        elif in_s:
            if ch == "'":
                in_s = False
        else:
            if ch == '"':
                in_d = True
            elif ch == "'":
                in_s = True
            elif ch == "#" and (i == 0 or content[i - 1] in " \t"):
                return content[:i].rstrip()
        i += 1
    return content.rstrip()


def _split_key(content):
    """Return (key, rest) when content is 'key: rest' or 'key:', else None."""
    i = 0
    if content and content[0] in "\"'":
        if content[0] == '"':
            key, i = _parse_double(content, 0)
        else:
            key, i = _parse_single(content, 0)
        rest = content[i:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return key, rest[1:].strip()
        return None
    if content and content[0] in "[{":
        return None
    while i < len(content):
        if content[i] == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i].strip(), content[i + 1:].strip()
        i += 1
    return None


def _unbalanced(text):
    depth = 0
    in_s = in_d = False
    i = 0
    while i < len(text):
        ch = text[i]
        if in_d:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_d = False
        elif in_s:
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                in_s = False
        else:
            if ch == '"':
                in_d = True
            elif ch == "'":
                in_s = True
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
        i += 1
    return in_s or in_d or depth > 0


class _Lines:
    def __init__(self, text):
        self.items = []
        for raw in text.splitlines():
            if raw.strip() in ("---", "...") or not raw.strip():
                continue
            if raw.lstrip().startswith("#"):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            self.items.append([indent, raw.strip(), raw])


def _gather_value(lines, idx, rest, indent):
    """Collect continuation lines for an inline value starting on line idx."""
    rest = _strip_comment(rest)
    j = idx + 1
    if rest and (rest[0] in "[{\"'"):
        text = rest
        while _unbalanced(text) and j < len(lines.items):
            sep = "\n" if text.endswith("\\") and text.lstrip().startswith('"') else " "
            if sep == "\n":
                text = text + "\n" + lines.items[j][1]
            else:
                text = text + " " + lines.items[j][1]
            j += 1
        return _parse_inline(text), j
    # plain scalar, possibly folded across more-indented lines
    text = rest
    while j < len(lines.items) and lines.items[j][0] > indent:
        nxt = lines.items[j][1]
        if nxt.startswith("- ") or nxt == "-" or _split_key(nxt) is not None:
            break
        text = text + " " + _strip_comment(nxt)
        j += 1
    return _parse_inline(text), j


def _block_scalar(lines, idx, header, indent):
    j = idx + 1
    collected = []
    while j < len(lines.items) and lines.items[j][0] > indent:
        collected.append(lines.items[j])
        j += 1
    if not collected:
        return "", j
    base = min(c[0] for c in collected)
    parts = [c[2][base:] for c in collected]
    if header.startswith(">"):
        text = " ".join(p.strip() for p in parts)
    else:
        text = "\n".join(parts)
    if not header.endswith("-"):
        text += "\n"
    return text, j


def _parse_block(lines, idx, indent):
    first = lines.items[idx][1]
    if first.startswith("- ") or first == "-":
        return _parse_seq(lines, idx, indent)
    return _parse_map(lines, idx, indent)


def _parse_seq(lines, idx, indent):
    result = []
    while idx < len(lines.items):
        ind, content, raw = lines.items[idx]
        if ind != indent or not (content.startswith("- ") or content == "-"):
            break
        rest = content[1:].lstrip()
        if not rest:
            if idx + 1 < len(lines.items) and lines.items[idx + 1][0] > indent:
                val, idx = _parse_block(lines, idx + 1, lines.items[idx + 1][0])
            else:
                val, idx = None, idx + 1
            result.append(val)
            continue
        new_indent = ind + (len(content) - len(rest))
        if rest.startswith("- ") or _split_key(rest) is not None:
            lines.items[idx] = [new_indent, rest, " " * new_indent + rest]
            val, idx = _parse_block(lines, idx, new_indent)
            result.append(val)
            continue
        val, idx = _gather_value(lines, idx, rest, indent)
        result.append(val)
    return result, idx


def _parse_map(lines, idx, indent):
    result = {}
    while idx < len(lines.items):
        ind, content, raw = lines.items[idx]
        if ind != indent:
            break
        if content.startswith("- ") or content == "-":
            break
        kv = _split_key(content)
        if kv is None:
            raise ValueError("cannot read YAML line: " + repr(raw))
        key, rest = kv
        rest = _strip_comment(rest)
        if not rest:
            if idx + 1 < len(lines.items):
                nind, ncontent, _ = lines.items[idx + 1]
                if nind > indent:
                    val, idx = _parse_block(lines, idx + 1, nind)
                elif nind == indent and (ncontent.startswith("- ") or ncontent == "-"):
                    val, idx = _parse_seq(lines, idx + 1, indent)
                else:
                    val, idx = None, idx + 1
            else:
                val, idx = None, idx + 1
        elif rest[0] in "|>" and re.match(r"^[|>][-+]?[0-9]?$", rest):
            val, idx = _block_scalar(lines, idx, rest, indent)
        else:
            val, idx = _gather_value(lines, idx, rest, indent)
        result[key] = val
    return result, idx


def parse_yaml(text):
    lines = _Lines(text)
    if not lines.items:
        return None
    val, _ = _parse_block(lines, 0, lines.items[0][0])
    return val


# ---------------------------------------------------------------------------


def _norm(values):
    """Type-aware normal form: booleans, numbers and strings never compare equal."""
    out = []
    for v in values:
        if isinstance(v, bool):
            out.append(("bool", v))
        elif isinstance(v, (int, float)):
            out.append(("num", v))
        elif isinstance(v, str):
            out.append(("str", v))
        else:
            out.append(("other", v))
    return out


COLUMNS = [
    ("vn", "string(5)", "((vn)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"),
    ("v", "string", "((v)::text = ANY ((ARRAY['b'::character varying, 'a'::character varying])::text[]))"),
    ("tx", "string", "(tx = ANY (ARRAY['a'::text, 'b'::text]))"),
    ("cn", "char(3)", "(cn = ANY (ARRAY['a'::bpchar, 'b'::bpchar]))"),
    ("i", "integer", "(i = ANY (ARRAY[1, 2, '-3'::integer]))"),
    ("bi", "bigint", "(bi = ANY (ARRAY[(1)::bigint, (2)::bigint, '3000000000'::bigint]))"),
    ("num", "decimal(5,2)", "(num = ANY (ARRAY[1.5, (2)::numeric, ('-3'::integer)::numeric]))"),
    ("f8", "float64", "(f8 = ANY (ARRAY[(1.5)::double precision, (2)::double precision]))"),
    ("b", "boolean", "(b = ANY (ARRAY[true, false]))"),
    ("b1", "boolean", "(b1 = true)"),
    ("Status", "string", "((\"Status\")::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"),
    ("order", "string", "(\"order\" = ANY (ARRAY['a'::text, 'b'::text]))"),
    ("q", "string", "(q = ANY (ARRAY['it''s'::text, 'a,b'::text, 'c)::text'::text, 'e\"f'::text, 'NULL'::text, '1'::text, ''::text]))"),
    ("one", "string(5)", "((one)::text = 'a'::text)"),
    ("onei", "integer", "(onei = 1)"),
    ("onen", "integer", "(onen = '-1'::integer)"),
]

EXPECTED = [
    ["a", "b"],
    ["b", "a"],
    ["a", "b"],
    ["a", "b"],
    [1, 2, -3],
    [1, 2, 3000000000],
    [1.5, 2, -3],
    [1.5, 2],
    [True, False],
    [True],
    ["a", "b"],
    ["a", "b"],
    ["it's", "a,b", "c)::text", "e\"f", "NULL", "1", ""],
    ["a"],
    [1],
    [-1],
]


def _catalog():
    mt = _manifest_types()
    columns = []
    checks = []
    for name, typ, expr in COLUMNS:
        columns.append({
            "name": name, "type": typ, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
        })
        checks.append({"name": "ck_a_" + name + "_values", "expression": expr,
                       "enforcement": "auto"})
    node = {
        "unique_id": "table.shop.a", "resource_type": "table", "package": None,
        "name": "a", "database": None, "schema": "shop", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": None,
    }
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": None,
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.shop.a": node},
    }
    return mt.manifest_from_dict(data)


def test_value_list_checks_become_accepted_values():
    files = reverse_engineer.to_model_files(_catalog())
    assert isinstance(files, dict) and files
    key = "shop/a.yml"
    if key not in files:
        matches = [k for k in files if k.replace("\\", "/").endswith("a.yml")]
        assert len(matches) == 1, list(files)
        key = matches[0]
    doc = parse_yaml(files[key])
    assert isinstance(doc, dict), files[key]
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1, files[key]
    entity = entities[0]
    assert "checks" not in entity, files[key]

    cols = entity["columns"]
    assert [c["name"] for c in cols] == [c[0] for c in COLUMNS], files[key]
    for col, expected in zip(cols, EXPECTED):
        got = col.get("accepted_values")
        assert isinstance(got, list), (col["name"], files[key])
        assert _norm(got) == _norm(expected), (col["name"], got, expected)