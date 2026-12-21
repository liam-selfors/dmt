# hotdocs-criterion: sha256:586cbdd5f0b19d1b652af8ca6129ac2b9570a720fc97121b7b3b370d634b7adc
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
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


def _column(name, type_text, nullable, default, identity, description, meta=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta if meta is not None else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, description, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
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


def _manifest_dict(manifest_types, project_name, nodes):
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_ac_diff_005_column_and_table_alterations_and_identity_warning():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    dialect = dialect_core.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    desired_node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        "T2",
        [
            _column("x", "string", False, "'A'", False, "X col"),
            _column("y", "integer", True, None, False, ""),
        ],
        "models/t.yml",
    )
    catalog_node = _node(
        "table.core.t",
        "table",
        None,
        "T",
        [
            _column("x", "string", True, "'a'", False, "",
                    meta={"physical_type": "VARCHAR"}),
            _column("y", "integer", True, None, True, "",
                    meta={"physical_type": "INTEGER"}),
        ],
        None,
    )

    manifest = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, "shop", {"entity.shop.t": desired_node})
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, None, {"table.core.t": catalog_node})
    )

    result = diff_engine.diff(
        manifest, catalog, dialect, {"entity.shop.t": {}}, previous=None
    )

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [
        c for c in changes
        if field(c, "kind") == "alter_column_nullable" and field(c, "column") == "x"
    ]
    assert len(nullable_changes) == 1, kinds
    assert field(field(nullable_changes[0], "detail"), "nullable") is False

    column_comment_changes = [
        c for c in changes
        if field(c, "kind") == "alter_column_comment" and field(c, "column") == "x"
    ]
    assert len(column_comment_changes) == 1, kinds

    assert "alter_table_comment" in kinds, kinds

    assert "alter_column_default" not in kinds, kinds

    y_changes = [c for c in changes if field(c, "column") == "y"]
    assert y_changes == [], [field(c, "kind") for c in y_changes]

    assert any(
        "cannot change identity of core.t.y" in str(w) for w in warnings
    ), warnings