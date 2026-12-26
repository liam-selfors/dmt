# hotdocs-criterion: sha256:cf57a9bb202177c62681134c2edba71dc84cb0bba30ed5948aaa861c6a10fa90
"""AC-REV-011: postgres index options and installed extensions (R-REV-010, D18)."""

import importlib.util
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


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, flow collections, scalars).
# ---------------------------------------------------------------------------

def _resolve_plain(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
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
        if any(c.isdigit() for c in t):
            return float(t)
    except ValueError:
        pass
    return t


def _parse_quoted(s, i):
    q = s[i]
    i += 1
    out = []
    while i < len(s):
        c = s[i]
        if q == "'":
            if c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(c)
            i += 1
        else:
            if c == "\\" and i + 1 < len(s):
                n = s[i + 1]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(n, n))
                i += 2
                continue
            if c == '"':
                return "".join(out), i + 1
            out.append(c)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_flow(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        items = []
        i = _skip_ws(s, i + 1)
        if s[i] == "]":
            return items, i + 1
        while True:
            v, i = _parse_flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "]":
                    return items, i + 1
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if c == "{":
        d = {}
        i = _skip_ws(s, i + 1)
        if s[i] == "}":
            return d, i + 1
        while True:
            k, i = _parse_flow_scalar(s, i, key=True)
            i = _skip_ws(s, i)
            if s[i] != ":":
                raise ValueError("bad flow mapping: " + repr(s))
            v, i = _parse_flow(s, i + 1)
            d[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "}":
                    return d, i + 1
                continue
            if s[i] == "}":
                return d, i + 1
            raise ValueError("bad flow mapping: " + repr(s))
    return _parse_flow_scalar(s, i)


def _parse_flow_scalar(s, i, key=False):
    i = _skip_ws(s, i)
    if s[i] in "'\"":
        return _parse_quoted(s, i)
    j = i
    while j < len(s) and s[j] not in ",]}":
        if s[j] == ":" and (j + 1 >= len(s) or s[j + 1] in " ,]}"):
            break
        j += 1
    text = s[i:j].strip()
    return (text if key else _resolve_plain(text)), j


def _parse_inline(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        v, _ = _parse_flow(t, 0)
        return v
    if t.startswith("'") or t.startswith('"'):
        v, _ = _parse_quoted(t, 0)
        return v
    return _resolve_plain(t)


def _split_key(content):
    """Return (key, rest) if content is a 'key: value' line, else None."""
    if content.startswith("[") or content.startswith("{"):
        return None
    i = 0
    if content and content[0] in "'\"":
        key, i = _parse_quoted(content, 0)
        i = _skip_ws(content, i)
        if i < len(content) and content[i] == ":":
            return key, content[i + 1:].strip()
        return None
    while i < len(content):
        if content[i] == ":" and (i + 1 == len(content) or content[i + 1] == " "):
            return content[:i].strip(), content[i + 1:].strip()
        if content[i] == " " and content[i + 1:i + 2] == "#":
            return None
        i += 1
    return None


def _strip_comment(content):
    in_q = None
    for idx, c in enumerate(content):
        if in_q:
            if c == in_q:
                in_q = None
        elif c in "'\"":
            in_q = c
        elif c == "#" and (idx == 0 or content[idx - 1] == " "):
            return content[:idx].rstrip()
    return content


def _yaml_load(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#") or raw.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        content = _strip_comment(raw.strip())
        if content:
            lines.append([indent, content])

    def is_seq(content):
        return content == "-" or content.startswith("- ")

    def parse_block(i, indent):
        if is_seq(lines[i][1]):
            return parse_seq(i, indent)
        return parse_map(i, indent)

    def parse_value_after(i, indent, rest):
        if rest == "":
            if i + 1 < len(lines):
                ni, nc = lines[i + 1]
                if ni > indent or (ni == indent and is_seq(nc)):
                    return parse_block(i + 1, ni)
            return None, i + 1
        return _parse_inline(rest), i + 1

    def parse_map(i, indent):
        d = {}
        while i < len(lines) and lines[i][0] == indent and not is_seq(lines[i][1]):
            kv = _split_key(lines[i][1])
            if kv is None:
                raise ValueError("expected mapping key: " + repr(lines[i][1]))
            key, rest = kv
            val, i = parse_value_after(i, indent, rest)
            d[key] = val
        return d, i

    def parse_seq(i, indent):
        items = []
        while i < len(lines) and lines[i][0] == indent and is_seq(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].lstrip(" ")
            if rest == "":
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    v, i = parse_block(i + 1, lines[i + 1][0])
                else:
                    v, i = None, i + 1
                items.append(v)
                continue
            offset = len(content) - len(rest)
            if is_seq(rest) or _split_key(rest) is not None:
                lines[i] = [indent + offset, rest]
                v, i = parse_block(i, indent + offset)
            else:
                v, i = _parse_inline(rest), i + 1
            items.append(v)
        return items, i

    if not lines:
        return None
    value, _ = parse_block(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------


def _node():
    return {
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
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "label", "type": "text", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {"name": "ix_g", "columns": ["label"], "unique": False,
             "postgres": {"method": "gin", "opclass": ["ext.gin_trgm_ops"]}},
            {"name": "ix_o", "columns": ["label"], "unique": False,
             "postgres": {"method": "btree", "opclass": ["text_pattern_ops"]}},
            {"name": "ix_p", "columns": ["id"], "unique": False},
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _catalog():
    mt = _load_manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.t": _node()},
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
    catalog = mt.manifest_from_dict(d)
    # Make sure the index postgres options survived the round trip.
    node = field(catalog, "nodes")["table.core.t"]
    ix_p = [ix for ix in field(node, "indexes") if field(ix, "name") == "ix_p"][0]
    assert field(ix_p, "postgres") is None
    return catalog


def _find_entity(files, name):
    for path, text in files.items():
        data = _yaml_load(text)
        if not isinstance(data, dict):
            continue
        for ent in data.get("entities") or []:
            if isinstance(ent, dict) and ent.get("name") == name:
                return path, ent
    raise AssertionError("entity " + repr(name) + " not found in " + repr(sorted(files)))


def test_ac_rev_011_postgres_index_options_and_installed_extensions():
    catalog = _catalog()

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)
    assert "core/t.yml" in files, sorted(files)

    _, entity = _find_entity({"core/t.yml": files["core/t.yml"]}, "t")
    indexes = {ix["name"]: ix for ix in entity.get("indexes") or []}
    assert set(indexes) >= {"ix_g", "ix_o", "ix_p"}, indexes

    assert indexes["ix_g"].get("postgres") == {"method": "gin", "opclass": ["ext.gin_trgm_ops"]}
    assert indexes["ix_g"]["columns"] == ["label"]

    assert indexes["ix_o"].get("postgres") == {"opclass": ["text_pattern_ops"]}
    assert indexes["ix_o"]["columns"] == ["label"]

    assert "postgres" not in indexes["ix_p"], indexes["ix_p"]
    assert indexes["ix_p"]["columns"] == ["id"]

    lines = reverse_engineer.installed_extensions(catalog)
    assert list(lines) == [
        "extension pg_trgm is installed in schema ext; add it to dmt_project.yml "
        "under postgres: extensions if the model needs it"
    ]