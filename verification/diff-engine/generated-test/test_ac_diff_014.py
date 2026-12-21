# hotdocs-criterion: sha256:c58ab23e391b407690fd44f7f7bd896e44abab882d3f5317c1abe3f37779cf2d
import copy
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_dirs(slug):
    roots = []
    here = Path(diff_engine.__file__).resolve()
    roots.extend(here.parents)
    cwd = Path(os.getcwd()).resolve()
    roots.append(cwd)
    roots.extend(cwd.parents)
    seen = set()
    for r in roots:
        for base in ((r / slug) if r.name == "gen" else None, r / "gen" / slug):
            if base is None:
                continue
            key = str(base)
            if key in seen:
                continue
            seen.add(key)
            yield base


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for base in _candidate_dirs(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _col(mt, name, ctype="bigint", nullable=True, catalog=False):
    kwargs = dict(name=name, type=ctype, nullable=nullable)
    if catalog:
        kwargs["meta"] = {"physical_type": "BIGINT"}
    return mt.Column(**kwargs)


def _desired_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[_col(mt, "id", nullable=False)],
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            _col(mt, "id", nullable=False),
            _col(mt, "customer_id"),
            _col(mt, "region_id"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="test",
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
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _catalog(mt):
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=[_col(mt, "id", nullable=False, catalog=True)],
        original_file_path=None,
    )
    region = mt.Node(
        unique_id="table.core.region",
        resource_type="table",
        name="region",
        schema="core",
        columns=[_col(mt, "id", nullable=False, catalog=True)],
        original_file_path=None,
    )
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        name="orders",
        schema="core",
        columns=[
            _col(mt, "id", nullable=False, catalog=True),
            _col(mt, "customer_id", catalog=True),
            _col(mt, "region_id", catalog=True),
        ],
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
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in (customer, region, orders)},
    )


def _modes():
    return {
        "entity.shop.orders": {"fk_orders_customer": "test"},
        "entity.shop.customer": {},
    }


def _dialect(dc, drop_constraint):
    d = dc.BaseDialect()
    caps = d.capabilities
    try:
        new_caps = dataclasses.replace(caps, drop_constraint=drop_constraint)
    except TypeError:
        new_caps = copy.deepcopy(caps)
        setattr(new_caps, "drop_constraint", drop_constraint)
    d.capabilities = new_caps
    return d


def _changes_of(result, kind):
    return [c for c in field(result, "changes") if field(c, "kind") == kind]


def _detail_name(change):
    return field(field(change, "detail"), "name")


def test_ac_diff_014_test_mode_fk_kept_when_drop_constraint_unsupported():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    result = diff_engine.diff(_desired_manifest(mt), _catalog(mt), _dialect(dc, False), _modes())

    drops = _changes_of(result, "drop_constraint")
    assert len(drops) == 1, drops
    assert _detail_name(drops[0]) == "stray_fk"
    assert _changes_of(result, "add_constraint") == []

    result2 = diff_engine.diff(_desired_manifest(mt), _catalog(mt), _dialect(dc, True), _modes())
    names = sorted(_detail_name(c) for c in _changes_of(result2, "drop_constraint"))
    assert names == ["orders_customer_id_fkey", "stray_fk"], names