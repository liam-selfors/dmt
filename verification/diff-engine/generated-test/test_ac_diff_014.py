# hotdocs-criterion: sha256:8ac35f39c46189a924c3399293b113e2705b3d8dd473dd903bb29e6b3f3568e0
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    here = Path(diff_engine.__file__).resolve()
    roots = []
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        if (p / "gen").is_dir():
            roots.append(p / "gen")
    roots.append(Path.cwd() / "gen")
    seen = []
    for r in roots:
        if r in seen:
            continue
        seen.append(r)
        flat = r / slug / (module_name + ".py")
        pkg = r / slug / module_name / "__init__.py"
        if flat.is_file():
            yield flat
        elif pkg.is_file():
            yield pkg


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _DEPS[slug] = existing
        return existing
    path = next(iter(_candidate_paths(slug)), None)
    assert path is not None, "cannot locate dependency " + slug
    module = load_module(str(path), module_name)
    _DEPS[slug] = module
    return module


def mt():
    return _dep("manifest-types")


def dc():
    mt()
    return _dep("dialect-core")


def make_dialect(drop_constraint):
    d = dc()
    base_caps = getattr(d.BaseDialect, "capabilities", None)
    if not isinstance(base_caps, d.Capabilities):
        base_caps = d.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", drop_constraint=drop_constraint)

    class FakeDuckdb(d.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

    return FakeDuckdb()


def col(name):
    return mt().Column(name=name, type="integer", nullable=True, default=None,
                       identity=False, description="")


def make_node(unique_id, resource_type, name, columns, *, package, foreign_keys=None,
              checks=None, original_file_path=None):
    return mt().Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=foreign_keys or [],
        checks=checks or [],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def make_manifest(nodes, project_name):
    m = mt()
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def build_inputs(with_check):
    m = mt()
    orders_cols = ["id", "customer_id", "region_id"] + (["amount"] if with_check else [])
    desired_checks = (
        [m.Check(name="ck_orders_amount", expression="amount > 0", enforcement="test")]
        if with_check else []
    )
    desired_orders = make_node(
        "entity.shop.orders", "entity", "orders",
        [col(c) for c in orders_cols],
        package="shop",
        foreign_keys=[m.ForeignKey(
            name="fk_orders_customer", columns=["customer_id"],
            ref_unique_id="entity.shop.customer", referenced_columns=["id"],
            enforcement="test",
        )],
        checks=desired_checks,
        original_file_path="models/orders.yml",
    )
    desired_customer = make_node(
        "entity.shop.customer", "entity", "customer", [col("id")],
        package="shop", original_file_path="models/customer.yml",
    )
    manifest = make_manifest([desired_orders, desired_customer], "shop")

    catalog_checks = (
        [m.Check(name="ck_orders_amount", expression="amount > 0")]
        if with_check else []
    )
    cat_orders = make_node(
        "table.core.orders", "table", "orders",
        [col(c) for c in orders_cols],
        package=None,
        foreign_keys=[
            m.ForeignKey(
                name="orders_customer_id_fkey", columns=["customer_id"],
                ref_unique_id="table.core.customer", referenced_columns=["id"],
            ),
            m.ForeignKey(
                name="stray_fk", columns=["region_id"],
                ref_unique_id="table.core.region", referenced_columns=["id"],
            ),
        ],
        checks=catalog_checks,
    )
    cat_customer = make_node("table.core.customer", "table", "customer", [col("id")], package=None)
    cat_region = make_node("table.core.region", "table", "region", [col("id")], package=None)
    catalog = make_manifest([cat_orders, cat_customer, cat_region], None)

    orders_modes = {"fk_orders_customer": "test"}
    if with_check:
        orders_modes["ck_orders_amount"] = "test"
    modes = {"entity.shop.orders": orders_modes, "entity.shop.customer": {}}
    return manifest, catalog, modes


def _changes(cs):
    return list(field(cs, "changes"))


def _drops(cs):
    return [c for c in _changes(cs) if field(c, "kind") == "drop_constraint"]


def test_ac_diff_014_fk_test_mode_dropped_without_drop_constraint():
    manifest, catalog, modes = build_inputs(with_check=False)
    cs = diff_engine.diff(manifest, catalog, make_dialect(False), modes)

    drops = _drops(cs)
    assert len(drops) == 2
    assert [field(c, "constraint") for c in drops] == ["orders_customer_id_fkey", "stray_fk"]
    for c in drops:
        assert field(c, "detail")["name"] == field(c, "constraint")
        assert field(c, "relation_key") == "core.orders"
    assert not [c for c in _changes(cs) if field(c, "kind") == "add_constraint"]
    assert list(field(cs, "warnings")) == []


def test_ac_diff_014_check_test_mode_kept_with_warning():
    manifest, catalog, modes = build_inputs(with_check=True)
    cs = diff_engine.diff(manifest, catalog, make_dialect(False), modes)

    assert not [c for c in _changes(cs) if field(c, "constraint") == "ck_orders_amount"]
    assert list(field(cs, "warnings")) == [
        "keeping check ck_orders_amount on core.orders: the model sets its enforcement "
        "to test, but duckdb can't drop it without rebuilding the table, so the "
        "database still enforces it"
    ]


def test_ac_diff_014_drop_constraint_true_drops_both_fks():
    manifest, catalog, modes = build_inputs(with_check=False)
    cs = diff_engine.diff(manifest, catalog, make_dialect(True), modes)

    names = [field(c, "constraint") for c in _drops(cs)]
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names