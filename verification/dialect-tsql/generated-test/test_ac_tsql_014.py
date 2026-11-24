# hotdocs-criterion: sha256:2da4638788f5422c663a4be9492c123399f732597732757ab54b9068cb5b0dd7
import importlib.util
import os
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except (TypeError, ValueError):
            pass
    return load_module(str(path), "manifest_types")


def _column(default):
    return {
        "name": "status",
        "type": "string(10)",
        "nullable": True,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build():
    mt = _manifest_types()
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("'new'")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    manifest = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "sqlserver",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }
    m = mt.manifest_from_dict(manifest)
    o = field(m, "nodes")["entity.shop.orders"]

    column_cls = type(field(o, "columns")[0])

    def mk(default):
        return column_cls(**_column(default))

    return o, mk("'new'"), mk(None), mk("'old'")


def test_ac_tsql_014_alter_column_default_constraint_replacement():
    s = dialect_tsql.dialect("sqlserver")
    o, st, st0, st2 = _build()

    first = s.alter_column_default(o, st0, old=st)
    second = s.alter_column_default(o, st, old=st0)
    third = s.alter_column_default(o, st, old=st2)

    assert list(first) == ["ALTER TABLE core.orders DROP CONSTRAINT df_orders_status"]
    assert list(second) == [
        "ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status"
    ]
    assert list(third) == [
        "ALTER TABLE core.orders DROP CONSTRAINT df_orders_status",
        "ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status",
    ]