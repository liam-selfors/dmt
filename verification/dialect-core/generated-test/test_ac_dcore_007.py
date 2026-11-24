# hotdocs-criterion: sha256:d2a56f09d8a43e4c44ebf08de177c0fc349cf1778564b2d6e2c8334515a502d8
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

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


def _find_dep(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    cwd_gen = Path.cwd() / "gen" / slug
    candidates.append(cwd_gen)
    for parent in Path(dialect_core.__file__).resolve().parents:
        if parent.name == "gen":
            candidates.append(parent / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise RuntimeError("cannot locate dependency " + slug)


def _manifest_types():
    path, module_name = _find_dep("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _with_alter_add_fk_false(alter_add):
    if isinstance(alter_add, dict):
        new = dict(alter_add)
        new["foreign_key"] = False
        return new
    if dataclasses.is_dataclass(alter_add):
        return dataclasses.replace(alter_add, foreign_key=False)
    new = copy.copy(alter_add)
    setattr(new, "foreign_key", False)
    return new


def _restricted_caps():
    base = dialect_core.BaseDialect().capabilities
    alter_add = _with_alter_add_fk_false(field(base, "alter_add"))
    changes = dict(
        indexes=False,
        comments=False,
        rename_column=False,
        alter_add=alter_add,
    )
    if isinstance(base, dict):
        caps = copy.deepcopy(base)
        caps.update(changes)
        return caps
    if dataclasses.is_dataclass(base):
        return dataclasses.replace(base, **changes)
    caps = copy.deepcopy(base)
    for k, v in changes.items():
        setattr(caps, k, v)
    return caps


def _make_dialect_class(restricted):
    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = restricted

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = restricted
            except Exception:
                try:
                    object.__setattr__(self, "capabilities", restricted)
                except Exception:
                    pass

    return RestrictedDialect


def _alter_add_fk(caps):
    aa = field(caps, "alter_add")
    return field(aa, "foreign_key")


def _build():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
    )
    index = mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="All orders",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False, description="Order id"),
            mt.Column(name="customer_id", type="bigint", nullable=False, description="Customer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[fk],
        indexes=[index],
        original_file_path="models/orders.yml",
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


@pytest.fixture
def setup():
    restricted = _restricted_caps()
    cls = _make_dialect_class(restricted)
    manifest, orders, fk, index = _build()
    d = cls()
    caps = d.capabilities
    assert field(caps, "indexes") is False
    assert field(caps, "comments") is False
    assert field(caps, "rename_column") is False
    assert _alter_add_fk(caps) is False
    bound = d.bind(manifest)
    d = bound if bound is not None else d
    return d, orders, fk, index


def test_create_index_returns_empty_when_indexes_false(setup):
    d, orders, fk, index = setup
    assert d.create_index(orders, index) == []


def test_comment_table_returns_empty_when_comments_false(setup):
    d, orders, fk, index = setup
    assert d.comment_table(orders) == []


def test_rename_column_raises_when_rename_column_false(setup):
    d, orders, fk, index = setup
    with pytest.raises(dialect_core.UnsupportedOperation):
        d.rename_column(orders, "order_id", "id")


def test_add_foreign_key_constraint_raises_when_alter_add_false(setup):
    d, orders, fk, index = setup
    with pytest.raises(dialect_core.UnsupportedOperation):
        d.add_constraint(orders, "foreign_key", fk, "native")