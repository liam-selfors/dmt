# hotdocs-criterion: sha256:21c5c64133e0a6160920f7ce55eb0b357a61db1edb5c619e30e8870bbf24c63f
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in seen:
            seen.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in seen:
        seen.append(cwd_gen)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
        elif pkg.is_file():
            path = pkg
        else:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


CATALOG_DEFAULTS = [
    "0",
    "'-3'",
    "1.50",
    "0.0000001",
    "'1000'",
    "99999999999999999999999999999999999999",
    "0.3",
    "'10'",
]

DESIRED_DEFAULTS = [
    "0",
    "-3",
    "1.5",
    "1e-7",
    "1E+3",
    "99999999999999999999999999999999999999",
    "0.30000000000000004",
    "'10'",
]

TYPE_TEXT = "decimal(38,10)"


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _column(name, default, meta, printed=None):
    c = {
        "name": name,
        "type": TYPE_TEXT,
        "nullable": True,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }
    if printed is not None:
        c["default_printed"] = printed
    return c


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(project_name, nodes):
    return {
        "metadata": _metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_ac_diff_029_numeric_defaults_compare_as_decimals():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    names = ["c" + str(i + 1) for i in range(len(CATALOG_DEFAULTS))]

    catalog_columns = [
        _column(n, d, {"physical_type": "DECIMAL(38,10)"}, printed=d)
        for n, d in zip(names, CATALOG_DEFAULTS)
    ]
    desired_columns = [_column(n, d, {}) for n, d in zip(names, DESIRED_DEFAULTS)]

    catalog = mt.manifest_from_dict(
        _manifest_dict(
            None, {"table.core.t": _node("table.core.t", "table", None, catalog_columns, None)}
        )
    )
    manifest = mt.manifest_from_dict(
        _manifest_dict(
            "shop",
            {"entity.shop.t": _node("entity.shop.t", "entity", "shop", desired_columns, "models/t.yml")},
        )
    )

    dialect = dc.BaseDialect()
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    default_changes = [c for c in changes if field(c, "kind") == "alter_column_default"]

    assert len(default_changes) == 1, [
        (field(c, "kind"), field(c, "column")) for c in changes
    ]
    assert field(default_changes[0], "column") == "c7"