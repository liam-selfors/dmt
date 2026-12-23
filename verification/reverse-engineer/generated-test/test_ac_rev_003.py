# hotdocs-criterion: sha256:a9ed821d0bb3d1b123544f8e9868426c4bc7386ba766984529778643dfb1613d
"""AC-REV-003: constraint names and index names follow their own flags.

Given a catalog with table core.customer (columns id bigint not null,
email string(320); primary key pk_customer [id]; index ix_c [email]),
to_model_files writes primary key and index names according to
keep_constraint_names and keep_index_names independently.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import reverse_engineer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# A minimal YAML-subset reader (no third-party packages allowed)
# ---------------------------------------------------------------------------

def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif c == "\\" and quote == '"':
                i += 2
                continue
        else:
            if c in ("'", '"'):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in (" ", "\t")):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _bracket_balance(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif c == "\\" and quote == '"':
                i += 2
                continue
        else:
            if c in ("'", '"'):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        i += 1
    return depth


def _parse_scalar(text):
    t = text.strip()
    if t == "":
        return None
    if t.startswith('"') and t.endswith('"') and len(t) >= 2:
        return json.loads(t)
    if t.startswith("'") and t.endswith("'") and len(t) >= 2:
        return t[1:-1].replace("''", "'")
    if t in ("null", "Null", "NULL", "~"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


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
            out = []
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return out
            while True:
                out.append(self.value())
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.s[self.i] == "]":
                        self.i += 1
                        return out
                    continue
                if self.s[self.i] == "]":
                    self.i += 1
                    return out
                raise ValueError("bad flow sequence: " + self.s)
        if c == "{":
            self.i += 1
            out = {}
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                return out
            while True:
                key = self.value(stop=":,}")
                self.ws()
                if self.s[self.i] == ":":
                    self.i += 1
                    val = self.value()
                else:
                    val = None
                out[key] = val
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.s[self.i] == "}":
                        self.i += 1
                        return out
                    continue
                if self.s[self.i] == "}":
                    self.i += 1
                    return out
                raise ValueError("bad flow mapping: " + self.s)
        return self.value_scalar(",]}")

    def value_scalar(self, stop):
        self.ws()
        c = self.s[self.i]
        if c in ("'", '"'):
            start = self.i
            self.i += 1
            while self.i < len(self.s):
                d = self.s[self.i]
                if c == '"' and d == "\\":
                    self.i += 2
                    continue
                if d == c:
                    if c == "'" and self.i + 1 < len(self.s) and self.s[self.i + 1] == "'":
                        self.i += 2
                        continue
                    self.i += 1
                    break
                self.i += 1
            return _parse_scalar(self.s[start:self.i])
        start = self.i
        while self.i < len(self.s):
            d = self.s[self.i]
            if d in stop:
                break
            if d == ":" and (self.i + 1 >= len(self.s) or self.s[self.i + 1] in " ,]}"):
                break
            self.i += 1
        return _parse_scalar(self.s[start:self.i])


def _flow_value(self_value, stop=None):
    return self_value


# allow value(stop=...) for keys inside flow mappings
_orig_value = _Flow.value


def _value_with_stop(self, stop=None):
    if stop is not None:
        self.ws()
        if self.s[self.i] not in "[{":
            return self.value_scalar(stop)
    return _orig_value(self)


_Flow.value = _value_with_stop


def _parse_inline(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        return _Flow(t).value()
    return _parse_scalar(t)


def _split_key(text):
    """Return (key, rest) if text is 'key: ...' / 'key:', else None."""
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif c == "\\" and quote == '"':
                i += 2
                continue
        else:
            if c in ("'", '"'):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
                return _parse_scalar(text[:i]), text[i + 1:].strip()
        i += 1
    return None


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def yaml_load(src):
    raw = src.splitlines()
    lines = []
    for line in raw:
        if line.strip() in ("---", "..."):
            continue
        lines.append(line)

    # Keep raw lines for block scalars; build logical entries lazily.
    entries = []
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = _strip_comment(line)
        if stripped.strip() == "":
            entries.append(None)
            idx += 1
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        text = stripped.strip()
        # join multi-line flow collections
        while _bracket_balance(text) > 0 and idx + 1 < len(lines):
            idx += 1
            entries.append(None)
            text = text + " " + _strip_comment(lines[idx]).strip()
        entries.append([indent, text, idx])
        idx += 1

    items = [e for e in entries if e is not None]
    # keep raw line index for block scalars
    state = {"items": items}

    def parse_block(i, indent):
        if i >= len(items):
            return None, i
        if _is_seq_item(items[i][1]):
            return parse_seq(i, indent)
        return parse_map(i, indent)

    def parse_value_after_key(i, ind, rest):
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            raw_idx = items[i][2]
            collected = []
            j = i + 1
            while j < len(items) and items[j][0] > ind:
                j += 1
            end_raw = items[j][2] if j < len(items) else len(lines)
            block = lines[raw_idx + 1:end_raw]
            nonblank = [b for b in block if b.strip()]
            if nonblank:
                bi = min(len(b) - len(b.lstrip(" ")) for b in nonblank)
                collected = [b[bi:] if b.strip() else "" for b in block]
            while collected and collected[-1] == "":
                collected.pop()
            if rest.startswith("|"):
                text = "\n".join(collected)
            else:
                text = " ".join(c for c in collected if c)
            if not rest.endswith("-"):
                text += "\n"
            return text, j
        if rest == "":
            if i + 1 < len(items):
                nind, ntext, _ = items[i + 1]
                if nind > ind or (nind == ind and _is_seq_item(ntext)):
                    return parse_block(i + 1, nind)
            return None, i + 1
        return _parse_inline(rest), i + 1

    def parse_map(i, ind):
        out = {}
        while i < len(items) and items[i][0] == ind and not _is_seq_item(items[i][1]):
            split = _split_key(items[i][1])
            if split is None:
                raise ValueError("cannot parse line: " + items[i][1])
            key, rest = split
            val, i = parse_value_after_key(i, ind, rest)
            out[key] = val
        return out, i

    def parse_seq(i, ind):
        out = []
        while i < len(items) and items[i][0] == ind and _is_seq_item(items[i][1]):
            text = items[i][1]
            rest = text[1:].lstrip(" ")
            if rest == "":
                if i + 1 < len(items) and items[i + 1][0] > ind:
                    val, i = parse_block(i + 1, items[i + 1][0])
                else:
                    val, i = None, i + 1
                out.append(val)
                continue
            new_ind = ind + (len(text) - len(rest))
            if _is_seq_item(rest) or (
                _split_key(rest) is not None and not rest.startswith(("[", "{"))
            ):
                items[i] = [new_ind, rest, items[i][2]]
                val, i = parse_block(i, new_ind)
                out.append(val)
                continue
            out.append(_parse_inline(rest))
            i += 1
        return out, i

    if not items:
        return None
    first = items[0]
    value, _ = parse_block(0, first[0])
    return value


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def _catalog():
    mt = _load_dependency("manifest-types")
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="email", type="string(320)", nullable=True),
    ]
    node = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[mt.Index(name="ix_c", columns=["email"], unique=False)],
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


def _customer_entity(files):
    assert isinstance(files, dict) and files, "to_model_files returned no files"
    found = []
    for rel, text in files.items():
        data = yaml_load(text)
        if not isinstance(data, dict):
            continue
        for ent in data.get("entities") or []:
            if isinstance(ent, dict) and str(ent.get("name")) == "customer":
                found.append((rel, ent))
    assert len(found) == 1, "expected exactly one customer entity, got " + repr(
        [r for r, _ in found]
    )
    return found[0][1]


def _email_index(entity):
    indexes = entity.get("indexes") or []
    matches = [
        ix for ix in indexes
        if isinstance(ix, dict) and list(ix.get("columns") or []) == ["email"]
    ]
    assert len(matches) == 1, "expected one index on [email], got " + repr(indexes)
    return matches[0]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_constraint_names_off_keeps_index_name():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    entity = _customer_entity(files)
    assert entity.get("primary_key") == ["id"]
    index = _email_index(entity)
    assert index.get("name") == "ix_c"


def test_both_names_off_omits_index_name():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=False, keep_index_names=False
    )
    entity = _customer_entity(files)
    index = _email_index(entity)
    assert "name" not in index


def test_constraint_names_on_index_names_off():
    files = reverse_engineer.to_model_files(
        _catalog(), keep_constraint_names=True, keep_index_names=False
    )
    entity = _customer_entity(files)
    assert entity.get("primary_key") == {"columns": ["id"], "name": "pk_customer"}
    index = _email_index(entity)
    assert "name" not in index