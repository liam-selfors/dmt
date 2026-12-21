# hotdocs-criterion: sha256:28248fae9025c13d40439ea7f59fb0413bfed59f8bff71c545de0f02cbcbd8ad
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


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable, meta=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta or {},
        "renamed_from": None,
    }


def _entity(name, physical, renamed_from=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", False),
            _column("amount", "decimal(10,2)", True),
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": physical,
        "grants": [],
        "renamed_from": renamed_from,
        "original_file_path": "models/orders.yml",
    }


def _catalog_table(name):
    return {
        "unique_id": "table.core." + name,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", False, {"physical_type": "BIGINT"}),
            _column("amount", "decimal(10,2)", True,
                    {"physical_type": "DECIMAL(10,2)"}),
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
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


def test_ac_diff_021_renamed_entity_with_changed_physical_options_rebuilds():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    dialect = dc.BaseDialect()
    key = dialect.variant if dialect.name == "tsql" and dialect.variant else dialect.name

    old_physical = {key: {"partition_by": "id"}}
    new_physical = {key: {"partition_by": "amount"}}

    manifest = _manifest(
        mt, "shop", [_entity("orders", new_physical, renamed_from="was_orders")]
    )
    previous = _manifest(
        mt,
        "shop",
        [
            _entity("was_orders", old_physical),
            _entity("orders", old_physical, renamed_from="was_orders"),
        ],
    )
    catalog = _manifest(mt, None, [_catalog_table("was_orders")])

    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["rename_table", "rebuild_table"], kinds

    rename, rebuild = changes
    assert dict(field(rename, "detail")) == {"from": "was_orders", "to": "orders"}
    assert field(rebuild, "detail")["reason"] == "physical options changed"

    assert list(field(result, "unmanaged")) == []