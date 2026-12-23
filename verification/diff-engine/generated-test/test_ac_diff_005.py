# hotdocs-criterion: sha256:8ffc0b28b5f39b77706c863bdbe8c170f3ecd277562eb2a6fa110b95a95f73b2
import importlib.util
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable, default, identity, description, physical=None):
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
        "meta": ({"physical_type": physical} if physical else {}),
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, description, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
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


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def test_ac_diff_005_matched_column_differences():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    desired_node = _node(
        "entity.shop.t", "entity", "shop", "t", "T2",
        [
            _column("x", "string", False, "'A'", False, "X col"),
            _column("y", "bigint", False, None, True, ""),
        ],
        "models/t.yml",
    )
    catalog_node = _node(
        "table.core.t", "table", None, "t", "T",
        [
            _column("x", "string", True, "'a'", False, "", "VARCHAR"),
            _column("y", "bigint", False, None, False, "", "BIGINT"),
        ],
        None,
    )
    manifest = _manifest(mt, "shop", [desired_node])
    catalog = _manifest(mt, None, [catalog_node])

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    def kinds_for(kind, column=None):
        out = []
        for c in changes:
            if field(c, "kind") != kind:
                continue
            if column is not None and field(c, "column") != column:
                continue
            out.append(c)
        return out

    nullable_changes = kinds_for("alter_column_nullable", "x")
    assert len(nullable_changes) == 1, changes
    assert field(field(nullable_changes[0], "detail"), "nullable") is False

    assert len(kinds_for("alter_column_comment", "x")) == 1, changes
    assert len(kinds_for("alter_table_comment")) == 1, changes

    assert kinds_for("alter_column_default") == [], changes

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings

    y_changes = [c for c in changes if field(c, "column") == "y"]
    assert y_changes == [], y_changes