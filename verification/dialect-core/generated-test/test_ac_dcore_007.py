# hotdocs-criterion: sha256:b92980bd92601f91498440cac8c46cb814a27e03e423f4d30b28c949d10d9232
import dataclasses
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen")
    for gen in candidates:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _manifest_types():
    module_name = "manifest_types"
    try:
        path = _find_dependency_path("manifest-types")
    except Exception:
        return None
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        try:
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


def _restricted_capabilities(base_caps):
    alter_add = field(base_caps, "alter_add")
    if isinstance(alter_add, dict):
        new_alter_add = dict(alter_add)
        new_alter_add["foreign_key"] = False
    else:
        new_alter_add = dataclasses.replace(alter_add, foreign_key=False)
    if isinstance(base_caps, dict):
        caps = dict(base_caps)
        caps.update(indexes=False, comments=False, rename_column=False,
                    alter_add=new_alter_add)
        return dialect_core.Capabilities(**caps)
    return dataclasses.replace(
        base_caps,
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=new_alter_add,
    )


def _node_ns(**kwargs):
    defaults = dict(
        unique_id=None, resource_type="entity", package=None, name=None,
        database=None, schema=None, source_name=None, description="",
        subject_area=None, tags=[], owner=None, meta={}, columns=[],
        primary_key=None, unique_keys=[], foreign_keys=[], checks=[],
        indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path=None,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _column_ns(**kwargs):
    defaults = dict(
        name=None, type=None, nullable=True, default=None, identity=False,
        description="", classification=None, tags=[], accepted_values=None,
        meta={}, renamed_from=None, default_sql=False, default_printed=None,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _build(mt):
    if mt is not None:
        Node, Column, Key, FK, Index = (
            mt.Node, mt.Column, mt.KeyConstraint, mt.ForeignKey, mt.Index
        )
    else:
        Node, Column = _node_ns, _column_ns

        def Key(**k):
            return SimpleNamespace(**dict({"enforcement": "auto"}, **k))

        def FK(**k):
            return SimpleNamespace(**dict(
                {"on_delete": "no_action", "on_update": "no_action",
                 "cardinality": "many_to_one", "optional": False,
                 "enforcement": "auto"}, **k))

        def Index(**k):
            return SimpleNamespace(**dict({"unique": False}, **k))

    customer = Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=Key(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    fk = FK(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
    )
    index = Index(name="ix_orders_customer_id", columns=["customer_id"])
    orders = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Customer orders",
        columns=[
            Column(name="order_id", type="bigint", nullable=False),
            Column(name="customer_id", type="bigint", nullable=False,
                   description="The customer"),
            Column(name="amount", type="decimal(18,2)"),
        ],
        primary_key=Key(name="pk_orders", columns=["order_id"]),
        foreign_keys=[fk],
        indexes=[index],
        original_file_path="models/orders.yml",
    )
    manifest = None
    if mt is not None:
        try:
            manifest = mt.Manifest(
                metadata=mt.new_metadata(),
                project_name="shop",
                target_name="dev",
                adapter_type="duckdb",
                defaults={"enforcement": "auto", "strict_constraints": False},
                nodes={customer.unique_id: customer, orders.unique_id: orders},
            )
        except Exception:
            manifest = None
    if manifest is None:
        manifest = SimpleNamespace(
            metadata={}, project_name="shop", target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={customer.unique_id: customer, orders.unique_id: orders},
            api=None,
        )
    return manifest, orders, fk, index


def test_ac_dcore_007_unsupported_renderers():
    base_caps = dialect_core.BaseDialect().capabilities
    restricted = _restricted_capabilities(base_caps)

    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = restricted

    dialect = RestrictedDialect()
    if dialect.capabilities is not restricted:
        try:
            dialect.capabilities = restricted
        except Exception:
            pass

    manifest, orders, fk, index = _build(_manifest_types())
    try:
        dialect.bind(manifest)
    except Exception:
        pass

    caps = dialect.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert field(field(caps, "alter_add"), "foreign_key") is False

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "amount", "total")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")