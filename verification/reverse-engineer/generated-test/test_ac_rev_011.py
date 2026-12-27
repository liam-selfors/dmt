# hotdocs-criterion: sha256:bf5ebd1daf3e140b43bc3aae7bacd6e836cde4a38e4dce0102be786b92493bd2
"""AC-REV-011: index postgres options are written to the model, and
installed_extensions reports every catalog extension other than plpgsql."""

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


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# --------------------------------------------------------------------------
# A minimal YAML reader (no third-party packages): block mappings and
# sequences, flow collections, quoted and plain scalars, block scalars.
# --------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?\d+$")
_FLOAT_RE = re.compile(r"^[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?$")


def _scalar(text):
    text = text.strip()
    if text.startswith("'") and text.endswith("'") and len(text) >= 2:
        return text[1:-1].replace("''", "'")
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        return json.loads(text)
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(text):
        return int(text)
    if _FLOAT_RE.match(text):
        return float(text)
    return text


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " [{,:"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].strip()
        i += 1
    return text.strip()


def _depth(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in "'\"":
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        i += 1
    return depth


class _Flow:
    def __init__(self, s):
        self.s = s
        self.pos = 0

    def ws(self):
        while self.pos < len(self.s) and self.s[self.pos] in " \t":
            self.pos += 1

    def parse(self):
        v = self.value()
        return v

    def value(self):
        self.ws()
        s = self.s
        c = s[self.pos]
        if c == "[":
            self.pos += 1
            items = []
            self.ws()
            if s[self.pos] == "]":
                self.pos += 1
                return items
            while True:
                items.append(self.value())
                self.ws()
                if s[self.pos] == ",":
                    self.pos += 1
                    self.ws()
                    if s[self.pos] == "]":
                        self.pos += 1
                        return items
                    continue
                if s[self.pos] == "]":
                    self.pos += 1
                    return items
                raise ValueError("bad flow sequence: " + repr(s))
        if c == "{":
            self.pos += 1
            out = {}
            self.ws()
            if s[self.pos] == "}":
                self.pos += 1
                return out
            while True:
                key = self.value()
                self.ws()
                if s[self.pos] != ":":
                    raise ValueError("bad flow mapping: " + repr(s))
                self.pos += 1
                self.ws()
                if s[self.pos] in ",}":
                    val = None
                else:
                    val = self.value()
                out[key] = val
                self.ws()
                if s[self.pos] == ",":
                    self.pos += 1
                    self.ws()
                    if s[self.pos] == "}":
                        self.pos += 1
                        return out
                    continue
                if s[self.pos] == "}":
                    self.pos += 1
                    return out
                raise ValueError("bad flow mapping: " + repr(s))
        if c == "'":
            start = self.pos
            self.pos += 1
            while True:
                if s[self.pos] == "'":
                    if self.pos + 1 < len(s) and s[self.pos + 1] == "'":
                        self.pos += 2
                        continue
                    self.pos += 1
                    break
                self.pos += 1
            return _scalar(s[start:self.pos])
        if c == '"':
            start = self.pos
            self.pos += 1
            while s[self.pos] != '"':
                if s[self.pos] == "\\":
                    self.pos += 1
                self.pos += 1
            self.pos += 1
            return json.loads(s[start:self.pos])
        start = self.pos
        while self.pos < len(s):
            ch = s[self.pos]
            if ch in ",[]{}":
                break
            if ch == ":" and (self.pos + 1 == len(s) or s[self.pos + 1] in " ,]}"):
                break
            self.pos += 1
        return _scalar(s[start:self.pos])


def _split_key(content):
    if not content or content[0] in "[{":
        return None
    if content[0] in "'\"":
        q = content[0]
        i = 1
        while i < len(content):
            if q == "'" and content[i] == "'":
                if i + 1 < len(content) and content[i + 1] == "'":
                    i += 2
                    continue
                break
            if q == '"' and content[i] == "\\":
                i += 2
                continue
            if q == '"' and content[i] == '"':
                break
            i += 1
        j = i + 1
        while j < len(content) and content[j] == " ":
            j += 1
        if j < len(content) and content[j] == ":" and (j + 1 == len(content) or content[j + 1] == " "):
            return content[: i + 1], content[j + 1:]
        return None
    for i, c in enumerate(content):
        if c == "#" and i > 0 and content[i - 1] == " ":
            return None
        if c == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i], content[i + 1:]
    return None


def _is_seq_line(content):
    return content == "-" or content.startswith("- ")


def _parse_inline(lines, i, text, indent):
    text = _strip_comment(text)
    if text.startswith(("[", "{")):
        buf = text
        i += 1
        while _depth(buf) > 0 and i < len(lines):
            buf += " " + _strip_comment(lines[i][1])
            i += 1
        return _Flow(buf).parse(), i
    if text[:1] in ("|", ">"):
        i += 1
        parts = []
        while i < len(lines) and lines[i][0] > indent:
            parts.append(lines[i][1])
            i += 1
        joined = ("\n" if text[0] == "|" else " ").join(parts)
        if not text.endswith("-"):
            joined += "\n"
        return joined, i
    return _scalar(text), i + 1


def _parse_block(lines, i, indent):
    if _is_seq_line(lines[i][1]):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_seq(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_line(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if not rest:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                v, i = _parse_block(lines, i, lines[i][0])
            else:
                v = None
        else:
            new_indent = indent + (len(content) - len(rest))
            lines[i] = (new_indent, rest)
            if _is_seq_line(rest) or _split_key(rest) is not None:
                v, i = _parse_block(lines, i, new_indent)
            else:
                v, i = _parse_inline(lines, i, rest, new_indent)
        out.append(v)
    return out, i


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent:
        content = lines[i][1]
        if _is_seq_line(content):
            break
        kv = _split_key(content)
        if kv is None:
            raise ValueError("cannot read YAML line: " + repr(content))
        key, rest = kv
        key = _scalar(key)
        if _strip_comment(rest) == "":
            i += 1
            if i < len(lines) and (
                lines[i][0] > indent or (lines[i][0] == indent and _is_seq_line(lines[i][1]))
            ):
                v, i = _parse_block(lines, i, lines[i][0])
            else:
                v = None
        else:
            v, i = _parse_inline(lines, i, rest.strip(), indent)
        out[key] = v
    return out, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, stripped))
    if not lines:
        return None
    value, i = _parse_block(lines, 0, lines[0][0])
    return value


# --------------------------------------------------------------------------


def _column(name, type_, nullable):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _catalog(mt):
    node = {
        "unique_id": "table.core.t",
        "resource_type": "table",
        "package": None,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id", "bigint", False), _column("label", "string", True)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {
                "name": "ix_g",
                "columns": ["label"],
                "unique": False,
                "postgres": {"method": "gin", "opclass": ["ext.gin_trgm_ops"]},
            },
            {
                "name": "ix_o",
                "columns": ["label"],
                "unique": False,
                "postgres": {"method": "btree", "opclass": ["text_pattern_ops"]},
            },
            {"name": "ix_p", "columns": ["id"], "unique": False},
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    data = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.t": node},
        "platform": {
            "postgres": {
                "extensions": [
                    {"name": "plpgsql", "schema": "pg_catalog"},
                    {"name": "pg_trgm", "schema": "ext"},
                ],
                "opclasses": [],
            }
        },
    }
    catalog = mt.manifest_from_dict(data)
    # The manifest and index fields the criterion relies on survived the build.
    assert field(catalog, "platform") == data["platform"]
    return catalog


def _find_entity(files, name):
    text = files.get("core/t.yml")
    if text is None:
        for _path, candidate in files.items():
            doc = parse_yaml(candidate)
            if isinstance(doc, dict):
                for ent in doc.get("entities") or []:
                    if isinstance(ent, dict) and ent.get("name") == name:
                        return ent
        raise AssertionError("no model file for core.t among " + repr(sorted(files)))
    doc = parse_yaml(text)
    assert isinstance(doc, dict), text
    for ent in doc.get("entities") or []:
        if isinstance(ent, dict) and ent.get("name") == name:
            return ent
    raise AssertionError("entity t not in core/t.yml:\n" + text)


def test_ac_rev_011_index_postgres_options_and_installed_extensions():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    extensions = reverse_engineer.installed_extensions(catalog)

    assert isinstance(files, dict)
    assert "core/t.yml" in files, sorted(files)

    entity = _find_entity(files, "t")
    indexes = {ix["name"]: ix for ix in entity.get("indexes") or []}
    assert set(indexes) >= {"ix_g", "ix_o", "ix_p"}, files["core/t.yml"]

    assert indexes["ix_g"].get("postgres") == {
        "method": "gin",
        "opclass": ["ext.gin_trgm_ops"],
    }, files["core/t.yml"]
    assert indexes["ix_o"].get("postgres") == {"opclass": ["text_pattern_ops"]}, files["core/t.yml"]
    assert "postgres" not in indexes["ix_p"], files["core/t.yml"]

    assert list(extensions) == [
        "extension pg_trgm is installed in schema ext; add it to dmt_project.yml "
        "under postgres: extensions if the model needs it"
    ]