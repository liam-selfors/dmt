# hotdocs-criterion: sha256:12d9438814e92a443508aa4dc2e3399e6b05c6be7a1f53c33213bafe064752ac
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
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise AssertionError("cannot locate dependency " + slug)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_diff_037():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    def col(name, nullable):
        return mt.Column(name=name, type="integer", nullable=nullable)

    def entity(name, columns, **kw):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            schema="core",
            columns=columns,
            original_file_path="models/" + name + ".yml",
            **kw
        )

    def table(name, columns, **kw):
        return mt.Node(
            unique_id="table.core." + name,
            resource_type="table",
            package=None,
            name=name,
            schema="core",
            columns=columns,
            original_file_path=None,
            **kw
        )

    def manifest(nodes, project_name):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={n.unique_id: n for n in nodes},
        )

    customer = entity(
        "customer",
        [col("id", False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
    )
    orders = entity(
        "orders",
        [col("id", False), col("customer_id", False)],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_orders_ref", columns=["customer_id"])],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_1", expression="id > 0")],
    )
    items = entity(
        "items",
        [col("id", False)],
        checks=[mt.Check(name="ck_items_1", expression="id > 0")],
    )
    desired = manifest([customer, orders, items], "shop")

    cat_customer = table(
        "customer",
        [col("id", False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
    )
    cat_orders = table("orders", [col("id", False), col("customer_id", True)])
    catalog = manifest([cat_customer, cat_orders], None)

    modes = {
        "entity.shop.customer": {"pk_customer": "native"},
        "entity.shop.orders": {
            "pk_orders": "native",
            "uq_orders_ref": "native",
            "fk_orders_customer": "native",
            "ck_orders_1": "native",
        },
        "entity.shop.items": {"ck_items_1": "native"},
    }

    result = diff_engine.diff(desired, catalog, dc.BaseDialect(), modes)
    changes = list(field(result, "changes"))

    summary = [
        (
            field(c, "relation_key"),
            field(c, "kind"),
            field(c, "column"),
            field(c, "constraint"),
            field(c, "classification"),
        )
        for c in changes
    ]
    assert summary == [
        ("core.items", "create_table", None, None, "additive"),
        ("core.orders", "alter_column_nullable", "customer_id", None, "safe"),
        ("core.orders", "add_constraint", None, "ck_orders_1", "safe"),
        ("core.orders", "add_constraint", None, "fk_orders_customer", "safe"),
        ("core.orders", "add_constraint", None, "pk_orders", "safe"),
        ("core.orders", "add_constraint", None, "uq_orders_ref", "safe"),
    ], summary

    kinds = {
        "ck_orders_1": "check",
        "fk_orders_customer": "foreign_key",
        "pk_orders": "primary_key",
        "uq_orders_ref": "unique",
    }
    for c in changes:
        assert field(c, "unique_id") == {
            "core.items": "entity.shop.items",
            "core.orders": "entity.shop.orders",
        }[field(c, "relation_key")]
        if field(c, "kind") == "add_constraint":
            name = field(c, "constraint")
            assert field(c, "constraint_kind") == kinds[name]
            detail = field(c, "detail")
            assert detail["mode"] == "native"
            if name == "ck_orders_1":
                assert detail["expression"] == "id > 0"
        if field(c, "kind") == "alter_column_nullable":
            assert field(c, "detail")["nullable"] is False

    assert not any(
        field(c, "constraint") == "ck_items_1" for c in changes
    )