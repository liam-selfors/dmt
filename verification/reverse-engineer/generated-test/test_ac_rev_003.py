# hotdocs-criterion: sha256:1c36b03151c91f6a599eeef5a9d48540db436109c0c22b8ba83e007597397e28
"""AC-REV-003: constraint names follow keep_constraint_names, index names
follow keep_index_names on their own (R-REV-003)."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# Dependency loading (manifest-types), following the documented rules.
# ---------------------------------------------------------------------------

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


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A minimal YAML-subset reader (no third-party packages).
# ---------------------------------------------------------------------------

def _strip_comment(text):
    out = []
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            out.append(c)
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
            elif c == "\\" and quote == '"' and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " [{,:-"):
                quote = c
                out.append(c)
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                break
            else:
                out.append(c)
        i += 1
    return "".join(out).rstrip()


def _plain_scalar(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


class _Flow:
    def __init__(self, text):
        self.t = text
        self.i = 0

    def ws(self):
        while self.i < len(self.t) and self.t[self.i] in " \t\n":
            self.i += 1

    def value(self, stops):
        self.ws()
        c = self.t[self.i] if self.i < len(self.t) else ""
        if c == "[":
            self.i += 1
            items = []
            self.ws()
            if self.t[self.i] == "]":
                self.i += 1
                return items
            while True:
                items.append(self.value(",]"))
                self.ws()
                c = self.t[self.i]
                self.i += 1
                if c == "]":
                    return items
        if c == "{":
            self.i += 1
            d = {}
            self.ws()
            if self.t[self.i] == "}":
                self.i += 1
                return d
            while True:
                k = self.value(":,}")
                self.ws()
                if self.t[self.i] == ":":
                    self.i += 1
                    v = self.value(",}")
                else:
                    v = None
                d[k] = v
                self.ws()
                c = self.t[self.i]
                self.i += 1
                if c == "}":
                    return d
        if c == "'":
            return self.single()
        if c == '"':
            return self.double()
        start = self.i
        while self.i < len(self.t):
            ch = self.t[self.i]
            if ch in stops and not (ch == ":" and self.i + 1 < len(self.t)
                                    and self.t[self.i + 1] not in " \t,]}"):
                break
            self.i += 1
        return _plain_scalar(self.t[start:self.i])

    def single(self):
        self.i += 1
        out = []
        while True:
            c = self.t[self.i]
            if c == "'":
                if self.i + 1 < len(self.t) and self.t[self.i + 1] == "'":
                    out.append("'")
                    self.i += 2
                    continue
                self.i += 1
                return "".join(out)
            out.append(c)
            self.i += 1

    def double(self):
        start = self.i
        self.i += 1
        while True:
            c = self.t[self.i]
            if c == "\\":
                self.i += 2
                continue
            if c == '"':
                self.i += 1
                return json.loads(self.t[start:self.i])
            self.i += 1


def _scalar(text):
    text = text.strip()
    if text == "":
        return None
    p = _Flow(text)
    v = p.value("")
    return v


def _split_key(content):
    """Return (key, rest) if content is 'key: ...' or 'key:', else None."""
    quote = None
    i = 0
    if content and content[0] in "'\"":
        p = _Flow(content)
        key = p.single() if content[0] == "'" else p.double()
        rest = content[p.i:]
        if rest.startswith(":") and (len(rest) == 1 or rest[1] in " \t"):
            return key, rest[1:].strip()
        return None
    if content.startswith(("[", "{")):
        return None
    while i < len(content):
        c = content[i]
        if c == ":" and (i + 1 == len(content) or content[i + 1] in " \t"):
            return content[:i].strip(), content[i + 1:].strip()
        i += 1
    return None


def _parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            continue
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip()])

    def is_seq(content):
        return content == "-" or content.startswith("- ")

    def parse_block(i, indent):
        if is_seq(lines[i][1]):
            return parse_seq(i, indent)
        return parse_map(i, indent)

    def parse_value_after(i, parent_indent, rest):
        # rest: text after "key:" or "-"
        if rest in ("|", "|-", ">", ">-", "|+", ">+"):
            parts = []
            j = i + 1
            while j < len(lines) and lines[j][0] > parent_indent:
                parts.append(lines[j][1])
                j += 1
            sep = "\n" if rest.startswith("|") else " "
            return sep.join(parts), j
        if rest != "":
            return _scalar(rest), i + 1
        j = i + 1
        if j < len(lines) and (lines[j][0] > parent_indent or
                               (lines[j][0] == parent_indent and is_seq(lines[j][1]))):
            return parse_block(j, lines[j][0])
        return None, j

    def parse_map(i, indent):
        d = {}
        while i < len(lines) and lines[i][0] == indent and not is_seq(lines[i][1]):
            kv = _split_key(lines[i][1])
            assert kv is not None, "unparseable YAML line: " + repr(lines[i][1])
            key, rest = kv
            value, i = parse_value_after(i, indent, rest)
            d[key] = value
        return d, i

    def parse_seq(i, indent):
        items = []
        while i < len(lines) and lines[i][0] == indent and is_seq(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].strip()
            if rest == "":
                value, i = parse_value_after(i, indent, "")
                items.append(value)
                continue
            if is_seq(rest) or _split_key(rest) is not None:
                new_indent = indent + (len(content) - len(rest))
                lines[i] = [new_indent, rest]
                value, i = parse_block(i, new_indent)
                items.append(value)
                continue
            items.append(_scalar(rest))
            i += 1
        return items, i

    if not lines:
        return None
    if len(lines) == 1 and _split_key(lines[0][1]) is None and not is_seq(lines[0][1]):
        return _scalar(lines[0][1])
    value, _ = parse_block(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _catalog():
    mt = _load_manifest_types()
    node = {
        "unique_id": "table.core.customer",
        "resource_type": "table",
        "package": None,
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", False),
            _column("email", "string(320)", True),
        ],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [{"name": "ix_c", "columns": ["email"], "unique": False}],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(data)


def _customer_entity(files):
    assert "core/customer.yml" in files, sorted(files)
    doc = _parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict), doc
    entities = doc.get("entities") or []
    matches = [e for e in entities if isinstance(e, dict) and e.get("name") == "customer"]
    assert len(matches) == 1, doc
    return matches[0]


def _only_index(entity):
    indexes = entity.get("indexes") or []
    assert len(indexes) == 1, entity
    assert isinstance(indexes[0], dict), indexes
    assert indexes[0].get("columns") == ["email"], indexes
    return indexes[0]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_constraint_names_omitted_index_name_kept():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    entity = _customer_entity(files)
    assert entity.get("primary_key") == ["id"], entity
    index = _only_index(entity)
    assert index.get("name") == "ix_c", index


def test_constraint_and_index_names_both_omitted():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=False, keep_index_names=False
    )
    entity = _customer_entity(files)
    assert entity.get("primary_key") == ["id"], entity
    index = _only_index(entity)
    assert "name" not in index, index


def test_constraint_names_kept_index_name_omitted():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=True, keep_index_names=False
    )
    entity = _customer_entity(files)
    assert entity.get("primary_key") == {"columns": ["id"], "name": "pk_customer"}, entity
    index = _only_index(entity)
    assert "name" not in index, index