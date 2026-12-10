# hotdocs-criterion: sha256:50e6d40f7fc2a3dd73c6ef10748154c6b06599fdcc2c3c37f04a1ef6b36b722a
import importlib.util
import inspect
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


def _load_dependency(slug):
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


def _column(name, logical, physical):
    return {
        "name": name,
        "type": logical,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, indexes, catalog):
    cols = [
        _column("id", "bigint", "BIGINT"),
        _column("amount", "decimal(12,2)", "DECIMAL(12,2)"),
        _column("customer_id", "bigint", "BIGINT"),
    ]
    if catalog:
        physical = {"id": "BIGINT", "amount": "DECIMAL(12,2)", "customer_id": "BIGINT"}
        for c in cols:
            c["meta"] = {"physical_type": physical[c["name"]]}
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
        "columns": cols,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None if catalog else "models/orders.yml",
    }


def _build(manifest_types):
    catalog_node = _node(
        "table.core.orders",
        "table",
        None,
        [
            {"name": "ix_amt", "columns": ["amount"], "unique": False},
            {"name": "ix_gone", "columns": ["customer_id"], "unique": False},
        ],
        catalog=True,
    )
    entity_node = _node(
        "entity.shop.orders",
        "entity",
        "shop",
        [
            {"name": "ix_amt", "columns": ["amount", "customer_id"], "unique": False},
            {"name": "ix_cust", "columns": ["customer_id"], "unique": False},
        ],
        catalog=False,
    )
    manifest_d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": entity_node},
    }
    catalog_d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.orders": catalog_node},
    }
    return (
        manifest_types.manifest_from_dict(manifest_d),
        manifest_types.manifest_from_dict(catalog_d),
    )


def _norm(sql):
    if isinstance(sql, (list, tuple)):
        sql = "\n".join(sql)
    return re.sub(r"\s+", " ", str(sql)).strip().rstrip(";").strip()


def _classify(sql):
    s = _norm(sql)
    m = re.fullmatch(r"DROP INDEX (?:core\.)?(\w+)", s, re.IGNORECASE)
    if m:
        return ("drop_index", m.group(1), None)
    m = re.fullmatch(
        r"CREATE (?:UNIQUE )?INDEX (\w+) ON core\.orders ?\(([^)]*)\)", s, re.IGNORECASE
    )
    if m:
        cols = [c.strip() for c in m.group(2).split(",")]
        return ("create_index", m.group(1), cols)
    return ("other", s, None)


def test_ac_plan_017_replaced_index_dropped_before_recreated():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")
    manifest, catalog = _build(manifest_types)
    dialect = dialect_core.BaseDialect()

    kwargs = {}
    if "allow_destructive" in inspect.signature(migration_planner.plan).parameters:
        kwargs["allow_destructive"] = True
    p = migration_planner.plan(manifest, catalog, dialect, **kwargs)

    steps = list(field(p, "steps"))
    orders_steps = [s for s in steps if field(s, "relation_key") == "core.orders"]

    observed = [(field(s, "phase"),) + _classify(field(s, "sql")) for s in orders_steps]

    expected = [
        ("drop_constraint", "drop_index", "ix_amt", None),
        ("index", "create_index", "ix_amt", ["amount", "customer_id"]),
        ("index", "create_index", "ix_cust", ["customer_id"]),
        ("drop", "drop_index", "ix_gone", None),
    ]
    assert observed == expected, observed

    # ix_amt dropped exactly once and created exactly once, drop before create
    all_classified = [_classify(field(s, "sql")) for s in steps]
    drops = [i for i, c in enumerate(all_classified) if c[0] == "drop_index" and c[1] == "ix_amt"]
    creates = [i for i, c in enumerate(all_classified) if c[0] == "create_index" and c[1] == "ix_amt"]
    assert len(drops) == 1, all_classified
    assert len(creates) == 1, all_classified
    assert drops[0] < creates[0]

    # phase order of the whole plan is non-decreasing in execution order
    phase_order = [
        "create_schema", "drop_constraint", "rename", "create_table", "alter_column",
        "rebuild", "add_constraint", "index", "metadata", "drop",
    ]
    ranks = [phase_order.index(field(s, "phase")) for s in steps]
    assert ranks == sorted(ranks), [field(s, "phase") for s in steps]