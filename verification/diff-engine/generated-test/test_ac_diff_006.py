# hotdocs-criterion: sha256:aadcf81aca8008643ca09cdeda83592774a0bf1169650c8bee214dd0eb3b37a3
import dataclasses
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types")
        _DEPS["dc"] = _load_dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dialect():
    _, dc = _deps()

    class FakeDuckDB(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            base_caps = dc.BaseDialect.capabilities
            if isinstance(base_caps, property) or not dataclasses.is_dataclass(base_caps):
                base_caps = dc.BaseDialect().capabilities
            self.capabilities = dataclasses.replace(
                base_caps,
                dialect="duckdb",
                modes={
                    "primary_key": ["native"],
                    "unique": ["native", "informational"],
                    "foreign_key": ["native"],
                    "check": ["native"],
                },
            )

    return FakeDuckDB()


def _col(name):
    mt, _ = _deps()
    return mt.Column(name=name, type="integer")


def _manifest(nodes, project_name):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _desired():
    mt, _ = _deps()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[_col("id")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[_col("id"), _col("ref"), _col("customer_id")],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_orders_ref", columns=["ref"])],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/orders.yml",
    )
    return _manifest([customer, orders], "shop")


def _catalog(fk_ref):
    mt, _ = _deps()
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        schema="core",
        columns=[_col("id")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path=None,
    )
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[_col("id"), _col("ref"), _col("customer_id")],
        primary_key=mt.KeyConstraint(name="orders_id_pkey", columns=["ID"]),
        unique_keys=[mt.KeyConstraint(name="orders_ref_key", columns=["ref"])],
        foreign_keys=[
            mt.ForeignKey(
                name="x_fk",
                columns=["customer_id"],
                ref_unique_id=fk_ref,
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    return _manifest([customer, orders], None)


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
    "entity.shop.customer": {"pk_customer": "native"},
}

CONSTRAINT_KINDS = ("add_constraint", "drop_constraint", "validate_constraint")
KEY_KINDS = ("primary_key", "unique", "foreign_key", "check")


def _constraint_changes(cs):
    return [
        c
        for c in field(cs, "changes")
        if field(c, "kind") in CONSTRAINT_KINDS
        or field(c, "constraint_kind") in KEY_KINDS
    ]


def _detail_get(change, key):
    detail = field(change, "detail")
    if detail is None:
        return None
    if isinstance(detail, dict):
        return detail.get(key)
    return getattr(detail, key, None)


def test_ac_diff_006_structural_match_no_changes():
    cs = diff_engine.diff(_desired(), _catalog("table.core.customer"), _dialect(), MODES)
    assert _constraint_changes(cs) == []


def test_ac_diff_006_fk_different_reference_add_and_drop():
    cs = diff_engine.diff(_desired(), _catalog("table.core.client"), _dialect(), MODES)
    changes = _constraint_changes(cs)

    adds = [
        c
        for c in changes
        if field(c, "kind") == "add_constraint"
        and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1
    add = adds[0]
    assert field(add, "relation_key") == "core.orders"
    assert field(add, "constraint_kind") == "foreign_key"
    assert _detail_get(add, "mode") == "native"

    drops = [
        c
        for c in changes
        if field(c, "kind") == "drop_constraint" and _detail_get(c, "name") == "x_fk"
    ]
    assert len(drops) == 1
    drop = drops[0]
    assert field(drop, "relation_key") == "core.orders"
    assert field(drop, "constraint") == "x_fk"
    assert field(drop, "constraint_kind") == "foreign_key"

    # The primary and unique keys still match structurally.
    others = [c for c in changes if c is not add and c is not drop]
    assert others == []