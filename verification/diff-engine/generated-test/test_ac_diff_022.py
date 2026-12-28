# hotdocs-criterion: sha256:e5e652ec1ddfc1468d9d2e6861aa51549ec0dfc65eeb5a5351e17c60390a7eba
import dataclasses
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


def _gen_candidates():
    seen = []
    starts = []
    f = getattr(diff_engine, "__file__", None)
    if f:
        starts.append(Path(f).resolve())
    starts.append(Path(os.getcwd()).resolve())
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _deps():
    mt = _dep("manifest-types", "Node")
    dc = _dep("dialect-core", "BaseDialect")
    return mt, dc


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dialect(dc):
    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="duckdb"
            )

    return FakeDuckDialect()


def _desired(mt):
    customer = mt.Node(
        unique_id="source.shop.raw.customer",
        resource_type="source",
        package="shop",
        name="customer",
        database=None,
        schema="raw",
        source_name="raw",
        columns=[mt.Column(name="id", type="integer")],
        original_file_path="models/sources.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[mt.Column(name="customer_id", type="integer")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_r",
                columns=["customer_id"],
                ref_unique_id="source.shop.raw.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, customer.unique_id: customer},
    )


def _catalog(mt, ref_unique_id):
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=[mt.Column(name="customer_id", type="integer")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_r",
                columns=["CUSTOMER_ID"],
                ref_unique_id=ref_unique_id,
                referenced_columns=["ID"],
            )
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders},
    )


def _modes():
    return {"entity.shop.orders": {"fk_orders_r": "native"}}


def test_fk_to_source_matches_catalog_by_ref_relation_key():
    mt, dc = _deps()
    cs = diff_engine.diff(
        _desired(mt), _catalog(mt, "table.raw.customer"), _dialect(dc), _modes()
    )
    changes = list(field(cs, "changes"))
    assert changes == [], [field(c, "kind") for c in changes]


def test_fk_with_different_ref_table_is_dropped_and_added():
    mt, dc = _deps()
    cs = diff_engine.diff(
        _desired(mt), _catalog(mt, "table.raw.client"), _dialect(dc), _modes()
    )
    changes = list(field(cs, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["drop_constraint", "add_constraint"], kinds
    for c in changes:
        assert field(c, "constraint") == "fk_orders_r"
        assert field(c, "constraint_kind") == "foreign_key"
        assert field(c, "relation_key") == "core.orders"