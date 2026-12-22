# hotdocs-criterion: sha256:836cb520e3d2ec33bfdd00669570a3962685a12b71d44ff79eb220ca18d2b064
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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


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


def _column(name, type_, *, nullable, default, identity, meta=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta or {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "orders",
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


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": nodes,
        }
    )


def test_identity_difference_warns_and_produces_no_change():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    desired_node = _node(
        "entity.shop.orders",
        "entity",
        "shop",
        [_column("id", "integer", nullable=False, default=None, identity=False)],
        "models/orders.yml",
    )
    catalog_node = _node(
        "table.core.orders",
        "table",
        None,
        [
            _column(
                "id",
                "integer",
                nullable=False,
                default="nextval('s')",
                identity=True,
                meta={"physical_type": "INTEGER"},
            )
        ],
        None,
    )

    manifest = _manifest(mt, "shop", {"entity.shop.orders": desired_node})
    catalog = _manifest(mt, None, {"table.core.orders": catalog_node})

    dialect = dc.BaseDialect()
    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    assert changes == [], "expected no change, got: " + repr(changes)
    expected = "cannot change identity of core.orders.id"
    assert any(expected in str(w) for w in warnings), (
        "expected warning " + repr(expected) + " in " + repr(warnings)
    )