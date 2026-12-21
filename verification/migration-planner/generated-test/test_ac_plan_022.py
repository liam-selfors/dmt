# hotdocs-criterion: sha256:7141c64b31a7f72b7701f72f00afba37f2e72069616878c008037c784733acc5
import importlib.util
import os
import re
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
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


def _node(mt, name, columns, primary_key, foreign_keys):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=foreign_keys,
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _col(mt, name, nullable):
    return mt.Column(name=name, type="bigint", nullable=nullable)


def test_ac_plan_022_each_cycle_fk_declared_exactly_once():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    orders = _node(
        mt,
        "orders",
        [
            _col(mt, "id", False),
            _col(mt, "parent_id", True),
            _col(mt, "item_id", True),
        ],
        mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="native"),
        [
            mt.ForeignKey(
                name="fk_self",
                columns=["parent_id"],
                ref_unique_id="entity.shop.orders",
                referenced_columns=["id"],
                enforcement="native",
            ),
            mt.ForeignKey(
                name="fk_item",
                columns=["item_id"],
                ref_unique_id="entity.shop.item",
                referenced_columns=["id"],
                enforcement="native",
            ),
        ],
    )
    item = _node(
        mt,
        "item",
        [
            _col(mt, "id", False),
            _col(mt, "order_id", True),
        ],
        mt.KeyConstraint(name="pk_item", columns=["id"], enforcement="native"),
        [
            mt.ForeignKey(
                name="fk_order",
                columns=["order_id"],
                ref_unique_id="entity.shop.orders",
                referenced_columns=["id"],
                enforcement="native",
            ),
        ],
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": orders, "entity.shop.item": item},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())
    steps = field(p, "steps")
    sqls = [field(s, "sql") for s in steps]

    for fk in ("fk_self", "fk_item", "fk_order"):
        pattern = re.compile(
            r'CONSTRAINT\s+"?' + re.escape(fk) + r'"?\s+FOREIGN\s+KEY', re.IGNORECASE
        )
        declaring = [sql for sql in sqls if pattern.search(sql or "")]
        assert len(declaring) == 1, (
            fk + " declared by " + repr(len(declaring)) + " statements: " + repr(sqls)
        )