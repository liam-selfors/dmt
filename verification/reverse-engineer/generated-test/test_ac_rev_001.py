# hotdocs-criterion: sha256:ca6aa2b87d410c21887e40e95ea58ca5e8940780e4a20b355e7a901c456a602c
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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages allowed)
# ---------------------------------------------------------------------------

def _read_quoted(s, start):
    q = s[start]
    out = []
    j = start + 1
    n = len(s)
    if q == "'":
        while j < n:
            c = s[j]
            if c == "'":
                if j + 1 < n and s[j + 1] == "'":
                    out.append("'")
                    j += 2
                    continue
                return "".join(out), j + 1
            out.append(c)
            j += 1
        raise ValueError("unterminated single-quoted scalar: " + s)
    escapes = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\",
               '"': '"', "/": "/", " ": " ", "b": "\b", "f": "\f"}
    while j < n:
        c = s[j]
        if c == "\\" and j + 1 < n:
            e = s[j + 1]
            if e == "u" and j + 5 < n + 0 and j + 6 <= n:
                out.append(chr(int(s[j + 2:j + 6], 16)))
                j += 6
                continue
            if e == "x" and j + 4 <= n:
                out.append(chr(int(s[j + 2:j + 4], 16)))
                j += 4
                continue
            out.append(escapes.get(e, e))
            j += 2
            continue
        if c == '"':
            return "".join(out), j + 1
        out.append(c)
        j += 1
    raise ValueError("unterminated double-quoted scalar: " + s)


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", s):
        return float(s)
    return s


class _Flow:
    def __init__(self, s):
        self.s = s
        self.pos = 0

    def ws(self):
        while self.pos < len(self.s) and self.s[self.pos] in " \t\n":
            self.pos += 1

    def value(self):
        self.ws()
        s = self.s
        c = s[self.pos]
        if c == "[":
            self.pos += 1
            items = []
            while True:
                self.ws()
                if s[self.pos] == "]":
                    self.pos += 1
                    return items
                items.append(self.value())
                self.ws()
                if s[self.pos] == ",":
                    self.pos += 1
        if c == "{":
            self.pos += 1
            d = {}
            while True:
                self.ws()
                if s[self.pos] == "}":
                    self.pos += 1
                    return d
                k = self.value()
                self.ws()
                v = None
                if s[self.pos] == ":":
                    self.pos += 1
                    self.ws()
                    if s[self.pos] not in ",}":
                        v = self.value()
                d[k] = v
                self.ws()
                if s[self.pos] == ",":
                    self.pos += 1
        if c in "'\"":
            v, end = _read_quoted(s, self.pos)
            self.pos = end
            return v
        start = self.pos
        while self.pos < len(s):
            ch = s[self.pos]
            if ch in ",[]{}":
                break
            if ch == ":" and (self.pos + 1 >= len(s) or s[self.pos + 1] in " ,]}"):
                break
            self.pos += 1
        return _plain(s[start:self.pos])


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{":
        return _Flow(s).value()
    if s[0] in "'\"":
        v, _ = _read_quoted(s, 0)
        return v
    return _plain(s)


def _strip_comment(line):
    quote = None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(line) and line[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in "'\"" and (i == 0 or line[i - 1] in " \t:-[{,"):
                quote = c
            elif c == "#" and (i == 0 or line[i - 1] in " \t"):
                return line[:i]
        i += 1
    return line


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def _split_key(text):
    if not text:
        return None
    if text[0] in "[{":
        return None
    if text[0] in "'\"":
        try:
            key, end = _read_quoted(text, 0)
        except ValueError:
            return None
        rest = text[end:].lstrip()
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return key, rest[1:].strip()
        return None
    for k in range(len(text)):
        if text[k] == ":" and (k + 1 == len(text) or text[k + 1] == " "):
            return text[:k].rstrip(), text[k + 1:].strip()
    return None


def _parse_node(lines, i, ind):
    text = lines[i][1]
    if _is_seq(text):
        return _parse_seq(lines, i, ind)
    if _split_key(text) is not None:
        return _parse_map(lines, i, ind)
    val = text
    i += 1
    while i < len(lines) and lines[i][0] > ind:
        val += " " + lines[i][1]
        i += 1
    return _scalar(val), i


def _parse_seq(lines, i, ind):
    items = []
    while i < len(lines) and lines[i][0] == ind and _is_seq(lines[i][1]):
        rest = lines[i][1][1:]
        stripped = rest.lstrip(" ")
        if stripped == "":
            i += 1
            if i < len(lines) and lines[i][0] > ind:
                v, i = _parse_node(lines, i, lines[i][0])
            else:
                v = None
        else:
            newind = ind + 1 + (len(rest) - len(stripped))
            lines[i] = [newind, stripped]
            v, i = _parse_node(lines, i, newind)
        items.append(v)
    return items, i


def _parse_map(lines, i, ind):
    result = {}
    while i < len(lines) and lines[i][0] == ind:
        text = lines[i][1]
        if _is_seq(text):
            break
        kv = _split_key(text)
        if kv is None:
            raise ValueError("expected a mapping entry: " + text)
        key, val = kv
        i += 1
        if val == "":
            if i < len(lines) and (lines[i][0] > ind or (lines[i][0] == ind and _is_seq(lines[i][1]))):
                value, i = _parse_node(lines, i, lines[i][0])
            else:
                value = None
        elif val[0] in "|>":
            parts = []
            while i < len(lines) and lines[i][0] > ind:
                parts.append(lines[i][1])
                i += 1
            if val[0] == "|":
                value = "\n".join(parts)
            else:
                value = " ".join(parts)
            if "-" not in val:
                value += "\n"
        else:
            while i < len(lines) and lines[i][0] > ind:
                val += " " + lines[i][1]
                i += 1
            value = _scalar(val)
        result[key] = value
    return result, i


def yaml_load(text):
    lines = []
    for raw in text.splitlines():
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        if line.strip() in ("---", "..."):
            continue
        content = line.lstrip(" ")
        lines.append([len(line) - len(content), content])
    if not lines:
        return None
    value, _ = _parse_node(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------


def _build_catalog():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False, identity=True),
        mt.Column(name="email", type="string(320)", nullable=False),
        mt.Column(name="note", type="string", nullable=True, default="'x'", description="n"),
    ]
    pk = mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto")
    uid = "table.core.customer"
    node = mt.Node(
        unique_id=uid,
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        columns=columns,
        primary_key=pk,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={uid: node},
    )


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


def test_ac_rev_001_table_becomes_model_file():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)
    text = files["core/customer.yml"]
    assert isinstance(text, str)
    loaded = yaml_load(text)
    assert loaded == EXPECTED, json.dumps(loaded, indent=2) + "\n---\n" + text
    entity = loaded["entities"][0]
    assert list(entity.keys()) == ["name", "schema", "description", "columns", "primary_key"]
    for col in entity["columns"]:
        keys = list(col.keys())
        assert keys[:2] == ["name", "type"]