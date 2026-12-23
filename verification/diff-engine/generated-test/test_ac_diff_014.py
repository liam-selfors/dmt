# hotdocs-criterion: sha256:9d6c2f76b56b3476606f95ee5528b445c70a004ccbd35d0e5eb8ad0a5db5782b
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    paths = []
    for g in _gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            paths.append(flat)
        elif pkg.is_file():
            paths.append(pkg)
    return paths


_CACHE = {}


def _dependency(slug, marker_attrs):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")

    def looks_right(mod):
        return all(hasattr(mod, a) for a in marker_attrs)

    # Prefer the copy the component under test itself uses.
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and looks_right(value):
            _CACHE[slug] = value
            return value

    paths = _candidate_paths(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and looks_right(existing):
        existing_file = getattr(existing, "__file__", None)
        if existing_file:
            for path in paths:
                if os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    _CACHE[slug] = existing
                    return existing
    for path in paths:
        mod = load_module(str(path), module_name)
        if looks_right(mod):
            _CACHE[slug] = mod
            return mod
    if existing is not None and looks_right(existing):
        _CACHE[slug] = existing
        return existing
    pytest.fail("could not load dependency " + slug)


def _mt():
    return _dependency("manifest-types", ["Manifest", "Node", "ForeignKey", "Check"])


def _dc():
    return _dependency("dialect-core", ["BaseDialect", "Capabilities"])


def _col(name, type_text, physical, nullable=True):
    mt = _mt()
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        meta={"physical_type": physical},
    )


def _orders_columns():
    return [
        _col("id", "bigint", "BIGINT", nullable=False),
        _col("customer_id", "bigint", "BIGINT"),
        _col("region_id", "bigint", "BIGINT"),
        _col("amount", "decimal(10,2)", "DECIMAL(10,2)"),
    ]


def _customer_columns():
    return [_col("id", "bigint", "BIGINT", nullable=False)]


def _region_columns():
    return [_col("id", "bigint", "BIGINT", nullable=False)]


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _desired(with_check):
    mt = _mt()
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=_orders_columns(),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="test",
            )
        ],
        checks=(
            [mt.Check(name="ck_orders_amount", expression="amount > 0", enforcement="test")]
            if with_check
            else []
        ),
        original_file_path="models/orders.yml",
    )
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=_customer_columns(),
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="native"),
        original_file_path="models/customer.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, customer.unique_id: customer},
    )


def _catalog(with_check):
    mt = _mt()
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        name="orders",
        schema="core",
        columns=_orders_columns(),
        foreign_keys=[
            mt.ForeignKey(
                name="orders_customer_id_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            ),
            mt.ForeignKey(
                name="stray_fk",
                columns=["region_id"],
                ref_unique_id="table.core.region",
                referenced_columns=["id"],
            ),
        ],
        checks=(
            [mt.Check(name="ck_orders_amount", expression="amount > 0")]
            if with_check
            else []
        ),
        original_file_path=None,
    )
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=_customer_columns(),
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path=None,
    )
    region = mt.Node(
        unique_id="table.core.region",
        resource_type="table",
        name="region",
        schema="core",
        columns=_region_columns(),
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            orders.unique_id: orders,
            customer.unique_id: customer,
            region.unique_id: region,
        },
    )


def _modes(with_check):
    orders_modes = {"fk_orders_customer": "test"}
    if with_check:
        orders_modes["ck_orders_amount"] = "test"
    return {
        "entity.shop.orders": orders_modes,
        "entity.shop.customer": {"pk_customer": "native"},
    }


def _dialect(drop_constraint):
    d = _dc().BaseDialect()
    caps = d.capabilities
    if isinstance(caps, dict):
        new_caps = dict(caps)
        new_caps["drop_constraint"] = drop_constraint
    else:
        new_caps = dataclasses.replace(caps, drop_constraint=drop_constraint)
    d.capabilities = new_caps
    return d


def _changes_of_kind(cs, kind):
    return [c for c in field(cs, "changes") if field(c, "kind") == kind]


def _detail_name(change):
    detail = field(change, "detail") or {}
    return detail.get("name") if isinstance(detail, dict) else getattr(detail, "name", None)


def test_fk_dropped_without_drop_constraint_capability():
    cs = diff_engine.diff(_desired(False), _catalog(False), _dialect(False), _modes(False))
    drops = _changes_of_kind(cs, "drop_constraint")
    assert len(drops) == 2
    assert sorted(_detail_name(c) for c in drops) == ["orders_customer_id_fkey", "stray_fk"]
    assert _changes_of_kind(cs, "add_constraint") == []
    assert list(field(cs, "warnings")) == []


def test_check_of_mode_test_is_kept_with_warning():
    dialect = _dialect(False)
    cs = diff_engine.diff(_desired(True), _catalog(True), dialect, _modes(True))
    for c in field(cs, "changes"):
        assert field(c, "constraint") != "ck_orders_amount"
        assert _detail_name(c) != "ck_orders_amount"
    assert list(field(cs, "warnings")) == [
        "keeping check ck_orders_amount on core.orders: the model sets its "
        "enforcement to test, but " + dialect.name + " can't drop it without "
        "rebuilding the table, so the database still enforces it"
    ]


def test_fks_dropped_with_drop_constraint_capability():
    cs = diff_engine.diff(_desired(False), _catalog(False), _dialect(True), _modes(False))
    names = [_detail_name(c) for c in _changes_of_kind(cs, "drop_constraint")]
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names