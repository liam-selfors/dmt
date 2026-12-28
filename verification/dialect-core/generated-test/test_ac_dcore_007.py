# hotdocs-criterion: sha256:94a0609d674253816744f652ffa50032c594b9245579fdc5f28fe9b69b11fa59
import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dialect_core():
    import dialect_core

    return dialect_core


def _gen_dirs(dialect_core):
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    for p in Path(__file__).resolve().parents:
        g = p / "gen"
        if g.is_dir():
            dirs.append(g)
    return dirs


def _dependency_path(dialect_core, slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs(dialect_core):
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _manifest_types(dialect_core):
    module_name = "manifest_types"
    path = _dependency_path(dialect_core, "manifest-types")
    if path is not None:
        real = os.path.realpath(str(path))
        for mod in list(sys.modules.values()):
            f = getattr(mod, "__file__", None)
            if f and os.path.realpath(f) == real and hasattr(mod, "Node"):
                return mod
        return load_module(str(path), module_name)
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, "Node"):
        return existing
    pytest.fail("manifest-types dependency not found")


def _restricted_capabilities(base):
    alter_add = dict(field(base, "alter_add"))
    alter_add["foreign_key"] = False
    if isinstance(base, dict):
        caps = copy.deepcopy(base)
        caps.update(
            indexes=False, comments=False, rename_column=False, alter_add=alter_add
        )
        return caps
    return dataclasses.replace(
        base,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=alter_add,
    )


def _build(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
    )
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"])
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders placed by customers",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[fk],
        indexes=[index],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, fk, index


def test_unsupported_renderers_return_empty_or_raise():
    dialect_core = _dialect_core()
    mt = _manifest_types(dialect_core)
    manifest, orders, fk, index = _build(mt)

    restricted = _restricted_capabilities(dialect_core.BaseDialect().capabilities)

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = restricted

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = restricted

    dialect = RestrictedDialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(caps, "alter_add")["foreign_key"] is False

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "customer_id", "client_id")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")