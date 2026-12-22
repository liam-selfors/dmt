# hotdocs-criterion: sha256:8cf2cea612b2c68050666f821f727d62a91a008cf15da22fb056b803ac55a075
"""AC-REV-003: with keep_constraint_names False, primary key and index names are omitted."""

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


def _load_manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _build_catalog():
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
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "email",
                "type": "string(320)",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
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


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    return s


def _parse_flow_list(text):
    text = text.strip()
    assert text.startswith("[") and text.endswith("]"), "not a flow list: " + repr(text)
    inner = text[1:-1].strip()
    if not inner:
        return []
    assert "{" not in inner and ":" not in inner, "flow list holds mappings: " + repr(text)
    return [_unquote(p) for p in inner.split(",")]


def _find_key(lines, key, skip_values=()):
    """Yield (index, indent, inline_value) for lines whose key is `key`."""
    pat = re.compile(r"^(\s*)(?:-\s+)?" + re.escape(key) + r"\s*:(.*)$")
    for i, line in enumerate(lines):
        m = pat.match(line)
        if not m:
            continue
        value = m.group(2).strip()
        if value.split("#")[0].strip().lower() in skip_values:
            continue
        key_indent = line.index(key)
        yield i, key_indent, value


def _block_after(lines, i, key_indent):
    block = []
    for line in lines[i + 1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        ind = _indent(line)
        if ind > key_indent or (ind == key_indent and line.lstrip().startswith("- ")):
            block.append(line)
        else:
            break
    return block


def _primary_key(lines):
    found = list(_find_key(lines, "primary_key", skip_values=("true", "false")))
    assert len(found) == 1, "expected one entity-level primary_key, got " + repr(found)
    i, key_indent, value = found[0]
    if value:
        return _parse_flow_list(value)
    block = _block_after(lines, i, key_indent)
    assert block, "primary_key has no value"
    items = []
    for line in block:
        stripped = line.strip()
        assert stripped.startswith("- "), "primary_key is not a list: " + repr(block)
        item = stripped[2:].strip()
        assert not re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*:", item), (
            "primary_key list item is a mapping: " + repr(block)
        )
        items.append(_unquote(item))
    return items


def _index_text(lines):
    found = list(_find_key(lines, "indexes"))
    assert len(found) == 1, "expected one indexes key, got " + repr(found)
    i, key_indent, value = found[0]
    if value:
        return value, True
    block = _block_after(lines, i, key_indent)
    return "\n".join(block), False


def test_ac_rev_003_names_omitted_without_keep_constraint_names():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)
    assert isinstance(files, dict)
    assert len(files) == 1, repr(sorted(files))
    text = list(files.values())[0]
    assert isinstance(text, str)

    lines = text.splitlines()

    # primary_key is the short form list ["id"]
    assert _primary_key(lines) == ["id"]

    # the index exists, references email, and has no name key
    idx_text, inline = _index_text(lines)
    assert "email" in idx_text, "index on email missing: " + repr(idx_text)
    if inline:
        assert not re.search(r"(^|[{,\s])name\s*:", idx_text), repr(idx_text)
    else:
        for line in idx_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                stripped = stripped[2:].strip()
            assert not re.match(r"^name\s*:", stripped), (
                "index has a name key: " + repr(idx_text)
            )
            assert not re.search(r"[{,]\s*name\s*:", stripped), (
                "index has a name key: " + repr(idx_text)
            )

    # neither constraint name is written anywhere
    assert "pk_customer" not in text
    assert "ix_c" not in text