# hotdocs-criterion: sha256:8b4edb2843f81f39b67cbad50920e760e4ad3977a2dc81328bb09c74554a84c9
"""AC-REV-016 (R-REV-003): key names that can't compile are left out, and
with keep_index_names False an index on the same columns as an earlier
index of the table keeps its name."""

import importlib.util
import os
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


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages allowed).
# ---------------------------------------------------------------------------


def _strip_comment(line):
    out = []
    quote = None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            out.append(c)
            if quote == "'" and c == "'":
                if i + 1 < len(line) and line[i + 1] == "'":
                    out.append("'")
                    i += 1
                else:
                    quote = None
            elif quote == '"' and c == "\\":
                if i + 1 < len(line):
                    out.append(line[i + 1])
                    i += 1
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c == "#" and (i == 0 or line[i - 1] in " \t"):
                break
            if c in "'\"" and (i == 0 or line[i - 1] in " \t[{,:-"):
                quote = c
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def _plain_scalar(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        if t.lstrip("+-").isdigit():
            return int(t)
    except ValueError:
        pass
    try:
        if any(ch.isdigit() for ch in t) and all(ch in "0123456789+-.eE" for ch in t):
            return float(t)
    except ValueError:
        pass
    return t


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "/": "/", "0": "\0"}


class _Flow:
    def __init__(self, text):
        self.s = text
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c == "[":
            self.i += 1
            items = []
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return items
            while True:
                items.append(self.value())
                self.ws()
                c = self.s[self.i]
                self.i += 1
                if c == "]":
                    return items
                self.ws()
                if self.s[self.i] == "]":
                    self.i += 1
                    return items
        if c == "{":
            self.i += 1
            d = {}
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                return d
            while True:
                k = self.value(key=True) if False else self.scalar(stop=":,}")
                self.ws()
                if self.s[self.i] == ":":
                    self.i += 1
                    v = self.value()
                else:
                    v = None
                d[k] = v
                self.ws()
                c = self.s[self.i]
                self.i += 1
                if c == "}":
                    return d
                self.ws()
                if self.s[self.i] == "}":
                    self.i += 1
                    return d
        return self.scalar(stop=",]}")

    def scalar(self, stop):
        self.ws()
        c = self.s[self.i]
        if c == "'":
            self.i += 1
            out = []
            while True:
                ch = self.s[self.i]
                if ch == "'":
                    if self.i + 1 < len(self.s) and self.s[self.i + 1] == "'":
                        out.append("'")
                        self.i += 2
                        continue
                    self.i += 1
                    return "".join(out)
                out.append(ch)
                self.i += 1
        if c == '"':
            self.i += 1
            out = []
            while True:
                ch = self.s[self.i]
                if ch == "\\":
                    nxt = self.s[self.i + 1]
                    if nxt == "u":
                        out.append(chr(int(self.s[self.i + 2:self.i + 6], 16)))
                        self.i += 6
                        continue
                    out.append(_ESCAPES.get(nxt, nxt))
                    self.i += 2
                    continue
                if ch == '"':
                    self.i += 1
                    return "".join(out)
                out.append(ch)
                self.i += 1
        start = self.i
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch in stop:
                if ch == ":" and self.i + 1 < len(self.s) and self.s[self.i + 1] not in " \t":
                    self.i += 1
                    continue
                break
            self.i += 1
        return _plain_scalar(self.s[start:self.i])


def _inline_value(text):
    t = text.strip()
    if t == "":
        return None
    if t[0] in "[{'\"":
        return _Flow(t).value()
    return _plain_scalar(t)


def _split_key(text):
    """Return (key, rest) if text is a mapping entry, else None."""
    if text.startswith("'") or text.startswith('"'):
        f = _Flow(text)
        key = f.scalar(stop=":")
        rest = text[f.i:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] in " \t"):
            return key, rest[1:].strip()
        return None
    if text[:1] in "[{":
        return None
    i = 0
    while i < len(text):
        if text[i] == ":" and (i + 1 == len(text) or text[i + 1] in " \t"):
            return _plain_scalar(text[:i]) if False else text[:i].strip(), text[i + 1:].strip()
        i += 1
    return None


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _balanced(text):
    depth = 0
    quote = None
    for i, c in enumerate(text):
        if quote:
            if c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
    return depth <= 0


class _Block:
    def __init__(self, text):
        lines = []
        for raw in text.splitlines():
            s = _strip_comment(raw)
            if s.strip() == "" or s.strip() in ("---", "..."):
                continue
            lines.append(s)
        self.lines = lines

    def _gather(self, i, rest):
        # join multi-line flow collections
        while not _balanced(rest) and i + 1 < len(self.lines):
            i += 1
            rest = rest + " " + self.lines[i].strip()
        return i, rest

    def _block_scalar(self, i, indicator, parent_indent):
        parts = []
        j = i + 1
        while j < len(self.lines) and _indent(self.lines[j]) > parent_indent:
            parts.append(self.lines[j].strip())
            j += 1
        sep = "\n" if indicator.startswith("|") else " "
        val = sep.join(parts)
        if not indicator.endswith("-"):
            val += "\n"
        return j, val

    def parse(self, i, indent):
        line = self.lines[i]
        body = line[indent:]
        if body == "-" or body.startswith("- "):
            return self.seq(i, indent)
        return self.map(i, indent)

    def seq(self, i, indent):
        items = []
        while i < len(self.lines):
            line = self.lines[i]
            if _indent(line) != indent:
                break
            body = line[indent:]
            if not (body == "-" or body.startswith("- ")):
                break
            rest = body[1:].lstrip(" ")
            if rest == "":
                i += 1
                if i < len(self.lines) and _indent(self.lines[i]) > indent:
                    i, v = self.parse(i, _indent(self.lines[i]))
                else:
                    v = None
                items.append(v)
                continue
            col = indent + (len(body) - len(rest))
            if rest.startswith("- ") or _split_key(rest) is not None:
                self.lines[i] = " " * col + rest
                i, v = self.parse(i, col)
                items.append(v)
                continue
            if rest[:1] in "|>":
                i, v = self._block_scalar(i, rest, indent)
                items.append(v)
                continue
            i, rest = self._gather(i, rest)
            items.append(_inline_value(rest))
            i += 1
        return i, items

    def map(self, i, indent):
        d = {}
        while i < len(self.lines):
            line = self.lines[i]
            if _indent(line) != indent:
                break
            body = line[indent:]
            if body == "-" or body.startswith("- "):
                break
            kv = _split_key(body)
            if kv is None:
                raise ValueError("cannot parse YAML line: " + repr(line))
            key, rest = kv
            if rest == "":
                i += 1
                if i < len(self.lines) and _indent(self.lines[i]) > indent:
                    i, v = self.parse(i, _indent(self.lines[i]))
                elif i < len(self.lines) and _indent(self.lines[i]) == indent and (
                    self.lines[i][indent:] == "-" or self.lines[i][indent:].startswith("- ")
                ):
                    i, v = self.seq(i, indent)
                else:
                    v = None
                d[key] = v
                continue
            if rest[:1] in "|>":
                i, v = self._block_scalar(i, rest, indent)
                d[key] = v
                continue
            i, rest = self._gather(i, rest)
            d[key] = _inline_value(rest)
            i += 1
        return i, d


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        return _Flow(stripped).value()
    b = _Block(text)
    if not b.lines:
        return None
    _, v = b.parse(0, _indent(b.lines[0]))
    return v


# ---------------------------------------------------------------------------


def _catalog():
    mt = _manifest_types()
    node = {
        "unique_id": "table.shop.t",
        "resource_type": "table",
        "package": None,
        "name": "t",
        "database": None,
        "schema": "shop",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "a", "type": "integer", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "t pkey", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [{"name": "t-a", "columns": ["a"], "enforcement": "auto"}],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {"name": "ix_1", "columns": ["a"], "unique": False},
            {"name": "ix_2", "columns": ["a"], "unique": False},
            {"name": "ix_3", "columns": ["id"], "unique": False},
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.shop.t": node},
    }
    return mt.manifest_from_dict(d)


def _entity(files):
    assert "shop/t.yml" in files, sorted(files)
    doc = parse_yaml(files["shop/t.yml"])
    entities = [e for e in doc["entities"] if e.get("name") == "t"]
    assert len(entities) == 1, doc
    return entities[0]


def test_ac_rev_016_uncompilable_key_names_and_duplicate_index_names():
    catalog = _catalog()

    files = reverse_engineer.to_model_files(catalog)
    entity = _entity(files)
    assert entity.get("primary_key") == ["id"]
    assert entity.get("unique_keys") == [{"columns": ["a"]}]
    assert [ix.get("name") for ix in entity.get("indexes")] == ["ix_1", "ix_2", "ix_3"]

    files = reverse_engineer.to_model_files(
        catalog, keep_constraint_names=False, keep_index_names=False
    )
    entity = _entity(files)
    assert entity.get("indexes") == [
        {"columns": ["a"]},
        {"name": "ix_2", "columns": ["a"]},
        {"columns": ["id"]},
    ]