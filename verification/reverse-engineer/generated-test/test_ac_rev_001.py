# hotdocs-criterion: sha256:0d56b875df0363a02fa8c96cd88a3baf192a01e761f248faf312553f28b8eab0
import importlib.util
import json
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


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages allowed)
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


def _single_quoted(s):
    return s[1:-1].replace("''", "'")


def _double_quoted(s):
    return json.loads(s)


def _strip_comment(s):
    # remove a trailing " #comment" outside quotes
    in_single = False
    in_double = False
    i = 0
    while i < len(s):
        c = s[i]
        if in_single:
            if c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        elif in_double:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_double = False
        else:
            if c == "'":
                in_single = True
            elif c == '"':
                in_double = True
            elif c == "#" and (i == 0 or s[i - 1] in " \t"):
                return s[:i].rstrip()
        i += 1
    return s.rstrip()


class _Flow:
    def __init__(self, text):
        self.t = text
        self.i = 0

    def ws(self):
        while self.i < len(self.t) and self.t[self.i] in " \t\r\n":
            self.i += 1

    def value(self):
        self.ws()
        c = self.t[self.i]
        if c == "[":
            self.i += 1
            items = []
            self.ws()
            if self.t[self.i] == "]":
                self.i += 1
                return items
            while True:
                items.append(self.value())
                self.ws()
                c = self.t[self.i]
                self.i += 1
                if c == "]":
                    return items
                if c != ",":
                    raise ValueError("bad flow sequence")
                self.ws()
                if self.t[self.i] == "]":
                    self.i += 1
                    return items
        if c == "{":
            self.i += 1
            out = {}
            self.ws()
            if self.t[self.i] == "}":
                self.i += 1
                return out
            while True:
                k = self.value(key=True) if False else self.scalar(stop=":,}")
                self.ws()
                if self.t[self.i] != ":":
                    raise ValueError("bad flow mapping")
                self.i += 1
                out[k] = self.value()
                self.ws()
                c = self.t[self.i]
                self.i += 1
                if c == "}":
                    return out
                if c != ",":
                    raise ValueError("bad flow mapping")
                self.ws()
                if self.t[self.i] == "}":
                    self.i += 1
                    return out
        return self.scalar(stop=",]}")

    def scalar(self, stop):
        self.ws()
        c = self.t[self.i]
        if c == "'":
            j = self.i + 1
            while True:
                if self.t[j] == "'":
                    if j + 1 < len(self.t) and self.t[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            raw = self.t[self.i:j + 1]
            self.i = j + 1
            return _single_quoted(raw)
        if c == '"':
            j = self.i + 1
            while self.t[j] != '"':
                if self.t[j] == "\\":
                    j += 1
                j += 1
            raw = self.t[self.i:j + 1]
            self.i = j + 1
            return _double_quoted(raw)
        j = self.i
        while j < len(self.t):
            ch = self.t[j]
            if ch in stop:
                if ch == ":" and j + 1 < len(self.t) and self.t[j + 1] not in " \t":
                    j += 1
                    continue
                break
            j += 1
        raw = self.t[self.i:j]
        self.i = j
        return _plain_scalar(raw)


def _scalar(text):
    s = _strip_comment(text).strip()
    if s == "":
        return None
    if s[0] in "[{":
        return _Flow(s).value()
    if s[0] == "'" and s.endswith("'") and len(s) >= 2:
        return _single_quoted(s)
    if s[0] == '"' and s.endswith('"') and len(s) >= 2:
        return _double_quoted(s)
    return _plain_scalar(s)


def _split_key(content):
    # returns (key, rest) or None if not a mapping entry
    if content[0] in "'\"":
        q = content[0]
        j = 1
        while j < len(content):
            if content[j] == q:
                if q == "'" and j + 1 < len(content) and content[j + 1] == "'":
                    j += 2
                    continue
                break
            if q == '"' and content[j] == "\\":
                j += 1
            j += 1
        raw = content[:j + 1]
        after = content[j + 1:].lstrip()
        if not after.startswith(":"):
            return None
        key = _single_quoted(raw) if q == "'" else _double_quoted(raw)
        return key, after[1:]
    idx = content.find(": ")
    if idx == -1:
        if content.rstrip().endswith(":"):
            return _plain_scalar(content.rstrip()[:-1]), ""
        return None
    return _plain_scalar(content[:idx]), content[idx + 1:]


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    content = lines[i][1]
    if _is_seq(content):
        return _parse_seq(lines, i, indent)
    if _split_key(content) is not None:
        return _parse_map(lines, i, indent)
    return _scalar(content), i + 1


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:]
        stripped = rest.lstrip()
        if stripped == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            items.append(val)
            continue
        new_indent = indent + 1 + (len(rest) - len(stripped))
        lines[i] = (new_indent, stripped)
        val, i = _parse_block(lines, i, new_indent)
        items.append(val)
    return items, i


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            raise ValueError("bad mapping line: " + repr(lines[i][1]))
        key, rest = kv
        rest_clean = _strip_comment(rest).strip()
        i += 1
        if rest_clean == "":
            if i < len(lines) and (
                lines[i][0] > indent or (lines[i][0] == indent and _is_seq(lines[i][1]))
            ):
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
        elif rest_clean in ("|", "|-", "|+", ">", ">-", ">+"):
            block = []
            while i < len(lines) and lines[i][0] > indent:
                block.append(lines[i][1])
                i += 1
            joiner = "\n" if rest_clean.startswith("|") else " "
            val = joiner.join(block)
            if not rest_clean.endswith("-"):
                val += "\n"
        else:
            val = _scalar(rest)
        out[key] = val
    return out, i


def yaml_load(text):
    stripped_text = text.strip()
    if stripped_text.startswith("{") or stripped_text.startswith("["):
        try:
            return json.loads(stripped_text)
        except ValueError:
            pass
    lines = []
    for raw in text.splitlines():
        if raw.strip() == "" or raw.strip().startswith("#"):
            continue
        if raw.strip() in ("---", "..."):
            continue
        ind = len(raw) - len(raw.lstrip(" "))
        lines.append((ind, raw.strip()))
    if not lines:
        return None
    val, _ = _parse_block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# Test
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


def _catalog(mt):
    node = {
        "unique_id": "table.core.customer",
        "resource_type": "table",
        "package": None,
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customers",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False, identity=True),
            _column("email", "string(320)", nullable=False),
            _column("note", "string", default="'x'", description="n"),
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def test_ac_rev_001_table_becomes_model_file():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    result = reverse_engineer.to_model_files(catalog)

    assert isinstance(result, dict)
    assert "core/customer.yml" in result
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
    assert loaded == expected