# hotdocs-criterion: sha256:9a66e55b9200a12b61038958ad8f0dff6e13d83fe8fc66f264b44ba52dc017dc
"""AC-REV-008: reverse-engineered entity key order and constraint names.

Covers: R-REV-001
"""

import importlib.util
import re
import sys
from pathlib import Path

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


def _gen_dirs():
    dirs = []
    for p in Path(reverse_engineer.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
            break
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(path, module_name)
    raise AssertionError("dependency " + slug + " not found under any gen directory")


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "\r", "0": "\0"}


def _strip_comment(s):
    quote = None
    for k, ch in enumerate(s):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"" and (k == 0 or s[k - 1] in " [{,:"):
            quote = ch
            continue
        if ch == "#" and (k == 0 or s[k - 1] in " \t"):
            return s[:k]
    return s


def _plain(tok):
    tok = tok.strip()
    low = tok.lower()
    if low in ("", "null", "~"):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    if _INT_RE.match(tok):
        return int(tok)
    if _FLOAT_RE.match(tok):
        return float(tok)
    return tok


class _Flow:
    def __init__(self, s):
        self.s = s
        self.p = 0

    def ws(self):
        while self.p < len(self.s) and self.s[self.p] in " \t\n":
            self.p += 1

    def value(self, stops=",]}"):
        self.ws()
        s = self.s
        ch = s[self.p]
        if ch == "[":
            self.p += 1
            out = []
            while True:
                self.ws()
                if s[self.p] == "]":
                    self.p += 1
                    return out
                out.append(self.value())
                self.ws()
                if s[self.p] == ",":
                    self.p += 1
        if ch == "{":
            self.p += 1
            out = {}
            while True:
                self.ws()
                if s[self.p] == "}":
                    self.p += 1
                    return out
                k = self.value(stops=":,}")
                self.ws()
                if s[self.p] == ":":
                    self.p += 1
                    v = self.value()
                else:
                    v = None
                out[k] = v
                self.ws()
                if s[self.p] == ",":
                    self.p += 1
        if ch in "'\"":
            q = ch
            j = self.p + 1
            buf = []
            while j < len(s):
                c = s[j]
                if c == q:
                    if q == "'" and j + 1 < len(s) and s[j + 1] == "'":
                        buf.append("'")
                        j += 2
                        continue
                    break
                if q == '"' and c == "\\" and j + 1 < len(s):
                    buf.append(_ESCAPES.get(s[j + 1], s[j + 1]))
                    j += 2
                    continue
                buf.append(c)
                j += 1
            self.p = j + 1
            return "".join(buf)
        j = self.p
        while j < len(s) and s[j] not in stops:
            j += 1
        tok = s[self.p:j]
        self.p = j
        return _plain(tok)


def _scalar(s):
    s = _strip_comment(s).strip()
    if s and s[0] in "[{'\"":
        return _Flow(s).value()
    return _plain(s)


def _split_key(c):
    if not c or c[0] in "[{":
        return None
    quote = None
    for k, ch in enumerate(c):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"" and k == 0:
            quote = ch
            continue
        if ch == ":" and (k + 1 == len(c) or c[k + 1] in " \t"):
            return c[:k].strip(), c[k + 1:]
    return None


def _balanced(s):
    depth = 0
    quote = None
    for ch in s:
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth <= 0


def _is_seq(c):
    return c == "-" or c.startswith("- ")


class _Yaml:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            self.lines.append((indent, raw.rstrip()[indent:]))
        self.i = 0

    def parse(self):
        if not self.lines:
            return None
        return self.block(self.lines[0][0])

    def block(self, indent):
        ind, c = self.lines[self.i]
        if _is_seq(c):
            return self.seq(ind)
        if _split_key(c) is not None:
            return self.mapping(ind)
        text = c
        self.i += 1
        if text.lstrip()[:1] in "[{":
            while not _balanced(text) and self.i < len(self.lines):
                text += " " + self.lines[self.i][1]
                self.i += 1
        return _scalar(text)

    def seq(self, indent):
        out = []
        while self.i < len(self.lines):
            ind, c = self.lines[self.i]
            if ind != indent or not _is_seq(c):
                break
            rest = c[1:].lstrip()
            if not rest:
                self.i += 1
                if self.i < len(self.lines) and self.lines[self.i][0] > indent:
                    out.append(self.block(self.lines[self.i][0]))
                else:
                    out.append(None)
            else:
                new_ind = indent + (len(c) - len(rest))
                self.lines[self.i] = (new_ind, rest)
                out.append(self.block(new_ind))
        return out

    def mapping(self, indent):
        out = {}
        while self.i < len(self.lines):
            ind, c = self.lines[self.i]
            if ind != indent or _is_seq(c):
                break
            kv = _split_key(c)
            if kv is None:
                break
            key, rest = kv
            key = _scalar(key) if key[:1] in "'\"" else key
            rest = _strip_comment(rest).strip()
            self.i += 1
            if rest == "":
                if self.i < len(self.lines) and self.lines[self.i][0] > indent:
                    val = self.block(self.lines[self.i][0])
                elif (
                    self.i < len(self.lines)
                    and self.lines[self.i][0] == indent
                    and _is_seq(self.lines[self.i][1])
                ):
                    val = self.seq(indent)
                else:
                    val = None
            elif rest[0] in "|>":
                parts = []
                while self.i < len(self.lines) and self.lines[self.i][0] > indent:
                    parts.append(self.lines[self.i][1])
                    self.i += 1
                sep = "\n" if rest[0] == "|" else " "
                val = sep.join(parts)
                if not rest.endswith("-") and parts:
                    val += "\n"
            else:
                text = rest
                if text[0] in "[{":
                    while not _balanced(text) and self.i < len(self.lines):
                        text += " " + self.lines[self.i][1]
                        self.i += 1
                val = _scalar(text)
            out[key] = val
        return out


def parse_yaml(text):
    return _Yaml(text).parse()


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _catalog():
    manifest_types = _load_dependency("manifest-types")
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
            _column("id", "bigint"),
            _column("email", "string(320)"),
            _column("age", "integer"),
        ],
        "primary_key": None,
        "unique_keys": [
            {"name": "uq_email", "columns": ["email"], "enforcement": "auto"}
        ],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_age", "expression": "age > 0", "enforcement": "auto"}
        ],
        "indexes": [
            {"name": "ix_u", "columns": ["email"], "unique": True},
            {"name": "ix_a", "columns": ["age"], "unique": False},
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return manifest_types.manifest_from_dict(data)


def _entity(files):
    assert isinstance(files, dict)
    assert list(files.keys()) == ["core/customer.yml"]
    doc = parse_yaml(files["core/customer.yml"])
    assert isinstance(doc, dict)
    assert doc.get("version") == 1
    entities = doc.get("entities")
    assert isinstance(entities, list) and len(entities) == 1
    return entities[0]


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------


def test_ac_rev_008_constraint_keys_order_and_names():
    catalog = _catalog()

    entity = _entity(reverse_engineer.to_model_files(catalog))
    assert list(entity.keys()) == [
        "name",
        "schema",
        "columns",
        "unique_keys",
        "checks",
        "indexes",
    ]
    assert entity["name"] == "customer"
    assert entity["schema"] == "core"
    assert [c["name"] for c in entity["columns"]] == ["id", "email", "age"]
    for col in entity["columns"]:
        assert "nullable" not in col
    assert entity["unique_keys"] == [{"name": "uq_email", "columns": ["email"]}]
    assert entity["checks"] == [{"name": "ck_age", "expression": "age > 0"}]
    assert entity["indexes"] == [
        {"name": "ix_u", "columns": ["email"], "unique": True},
        {"name": "ix_a", "columns": ["age"]},
    ]

    unnamed = _entity(
        reverse_engineer.to_model_files(catalog, keep_constraint_names=False)
    )
    assert unnamed["unique_keys"] == [{"columns": ["email"]}]
    assert unnamed["checks"] == [{"expression": "age > 0"}]
    assert unnamed["indexes"] == [
        {"columns": ["email"], "unique": True},
        {"columns": ["age"]},
    ]