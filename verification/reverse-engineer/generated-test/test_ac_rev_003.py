# hotdocs-criterion: sha256:9743112d847f60dc94b6b9e73f0b1d32d788b90ddae7890a2b33ed8a39e05055
"""AC-REV-003: with keep_constraint_names False, constraint names are omitted.

Given a catalog with table core.customer (columns id bigint not null,
email string(320); primary key pk_customer [id]; index ix_c [email])
When to_model_files is called with keep_constraint_names False
Then primary_key is ["id"] and the index has no name key
"""

import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _catalog():
    mt = _manifest_types()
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
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "email", "type": "string(320)", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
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
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": node},
    }
    return mt.manifest_from_dict(d)


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        return s[1:-1]
    return s


def _block(lines, i):
    """Return (rest_of_line, following child lines) for the key at lines[i]."""
    line = lines[i]
    m = re.match(r"^(\s*)(- )?([A-Za-z_]+):\s*(.*)$", line)
    key_indent = len(m.group(1)) + (2 if m.group(2) else 0)
    rest = m.group(4).strip()
    children = []
    for nxt in lines[i + 1:]:
        if not nxt.strip() or nxt.strip().startswith("#"):
            continue
        ind = _indent(nxt)
        if ind > key_indent or (ind == key_indent and nxt.lstrip().startswith("- ")):
            children.append(nxt)
        else:
            break
    return rest, children


def _entity_primary_keys(lines):
    """Values of every primary_key key whose value is not a boolean shorthand."""
    found = []
    for i, line in enumerate(lines):
        if not re.match(r"^\s*(- )?primary_key:", line):
            continue
        rest, children = _block(lines, i)
        if rest.lower() in ("true", "false"):
            continue
        found.append((rest, children))
    return found


def _as_scalar_list(rest, children):
    if rest:
        assert rest.startswith("[") and rest.endswith("]"), (
            "primary_key is not a plain list: " + repr(rest))
        inner = rest[1:-1].strip()
        assert "{" not in inner and ":" not in inner, repr(rest)
        return [_unquote(x) for x in inner.split(",") if x.strip()]
    values = []
    for c in children:
        s = c.strip()
        assert s.startswith("- "), "primary_key is not a plain list: " + repr(c)
        item = s[2:].strip()
        assert not re.match(r"^[A-Za-z_]+:", item), (
            "primary_key item is a mapping: " + repr(c))
        values.append(_unquote(item))
    return values


def test_ac_rev_003_names_omitted_when_keep_constraint_names_false():
    files = reverse_engineer.to_model_files(_catalog(), keep_constraint_names=False)
    assert isinstance(files, dict)
    assert "core/customer.yml" in files, sorted(files)
    text = files["core/customer.yml"]
    lines = text.splitlines()

    # Constraint names must not appear at all.
    assert "pk_customer" not in text
    assert "ix_c" not in text

    # primary_key is the plain list ["id"], not the long form {columns, name}.
    pks = _entity_primary_keys(lines)
    assert len(pks) == 1, "expected one entity-level primary_key, got " + repr(pks)
    rest, children = pks[0]
    assert _as_scalar_list(rest, children) == ["id"]

    # The index exists, covers email, and has no name key.
    idx_lines = [i for i, l in enumerate(lines) if re.match(r"^\s*(- )?indexes:", l)]
    assert len(idx_lines) == 1, text
    rest, children = _block(lines, idx_lines[0])
    block = rest + "\n" + "\n".join(children)
    assert "email" in block, block
    assert re.search(r"(^|[\s{,-])name\s*:", block) is None, block