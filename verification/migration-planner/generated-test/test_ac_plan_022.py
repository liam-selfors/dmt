# hotdocs-criterion: sha256:d978c9c832bfaebc4086b20d2aa07b13c5004001c3e0fc4298753e8ba660accb
import importlib.util
import os
import re
import sys
from pathlib import Path

import migration_planner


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
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, nullable=False):
    return {
        "name": name,
        "type": "bigint",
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


def _fk(name, cols, ref, ref_cols):
    return {
        "name": name,
        "columns": cols,
        "ref_unique_id": ref,
        "referenced_columns": ref_cols,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "native",
    }


def _node(name, columns, pk, fks):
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
        "columns": columns,
        "primary_key": pk,
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def test_ac_plan_022_cyclic_foreign_keys_each_declared_once():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    orders = _node(
        "orders",
        [_column("id"), _column("parent_id", True), _column("item_id", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        [
            _fk("fk_self", ["parent_id"], "entity.shop.orders", ["id"]),
            _fk("fk_item", ["item_id"], "entity.shop.item", ["id"]),
        ],
    )
    item = _node(
        "item",
        [_column("id"), _column("order_id", True)],
        {"name": "pk_item", "columns": ["id"], "enforcement": "native"},
        [_fk("fk_order", ["order_id"], "entity.shop.orders", ["id"])],
    )

    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": orders, "entity.shop.item": item},
    })
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })

    dialect = dc.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect)

    steps = field(p, "steps")
    sqls = [field(s, "sql") for s in steps]

    for fk_name in ("fk_self", "fk_item", "fk_order"):
        pattern = re.compile(
            r'CONSTRAINT\s+"?' + re.escape(fk_name) + r'"?\s+FOREIGN\s+KEY',
            re.IGNORECASE,
        )
        total = sum(len(pattern.findall(sql or "")) for sql in sqls)
        declaring = [sql for sql in sqls if pattern.search(sql or "")]
        assert len(declaring) == 1, (fk_name, sqls)
        assert total == 1, (fk_name, sqls)