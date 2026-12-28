# hotdocs-criterion: sha256:db5fb970abe7fafc50ccb5c405a1d6ec8d606531975e86f799c5df6d7adf131c
import dataclasses
import importlib.util
import os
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


def _load_package(path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=[os.path.dirname(path)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    found = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            found.append(p)
    return found


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    attr = getattr(migration_planner, module_name, None)
    if attr is not None and hasattr(attr, "__file__"):
        return attr
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return load_module(str(flat), module_name)
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return _load_package(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _make_dialect(dialect_core):
    BaseDialect = dialect_core.BaseDialect
    UnsupportedOperation = dialect_core.UnsupportedOperation
    lake_caps = dataclasses.replace(
        BaseDialect.capabilities, dialect="lake", alter_type=False
    )

    class LakeDialect(BaseDialect):
        name = "lake"
        variant = None
        capabilities = lake_caps

        def drop_constraint(self, n, kind, name):
            raise UnsupportedOperation("drop_constraint is not supported on lake")

    return LakeDialect()


def _column(mt, name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return mt.Column(name=name, type=type_text, meta=meta)


def _node(mt, unique_id, resource_type, package, name, columns, foreign_keys, path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="core",
        columns=columns,
        foreign_keys=foreign_keys,
        original_file_path=path,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_plan_014_rebuild_that_cannot_drop_fk_raises_plan_error():
    mt = load_dependency("manifest-types")
    dialect_core = load_dependency("dialect-core")
    UnsupportedOperation = dialect_core.UnsupportedOperation

    desired_customer = _node(
        mt, "entity.shop.customer", "entity", "shop", "customer",
        [_column(mt, "id", "integer")], [], "models/customer.yml",
    )
    desired_orders = _node(
        mt, "entity.shop.orders", "entity", "shop", "orders",
        [_column(mt, "id", "integer"), _column(mt, "amount", "decimal(12,2)")],
        [
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        "models/orders.yml",
    )
    manifest = _manifest(mt, "shop", [desired_customer, desired_orders])

    catalog_customer = _node(
        mt, "table.core.customer", "table", None, "customer",
        [_column(mt, "id", "integer", "INTEGER")], [], None,
    )
    catalog_orders = _node(
        mt, "table.core.orders", "table", None, "orders",
        [
            _column(mt, "id", "integer", "INTEGER"),
            _column(mt, "amount", "decimal(10,2)", "DECIMAL(10,2)"),
        ],
        [
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            )
        ],
        None,
    )
    catalog = _manifest(mt, None, [catalog_customer, catalog_orders])

    dialect = _make_dialect(dialect_core)

    raised = None
    try:
        migration_planner.plan(manifest, catalog, dialect)
    except Exception as exc:  # noqa: BLE001 - type inspected below
        raised = exc

    assert raised is not None, "plan did not raise"
    assert not isinstance(raised, UnsupportedOperation), (
        "UnsupportedOperation escaped plan: " + repr(raised)
    )
    assert isinstance(raised, migration_planner.PlanError), repr(raised)
    assert list(field(raised, "messages")) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]