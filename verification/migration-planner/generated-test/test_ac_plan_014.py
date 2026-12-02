# hotdocs-criterion: sha256:4e2e0f5c65216467239bdb685321dc4ec4efc9faabba9dd13c4c8a05270c8467
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def find_gen():
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and (p / "dialect-core").is_dir():
                return p
            cand = p / "gen"
            if (cand / "dialect-core").is_dir() and (cand / "manifest-types").is_dir():
                return cand
    return None


def load_dependency(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_lake_dialect(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    LakeDialect.name = "lake"
    return LakeDialect()


def build_inputs(mt):
    def col(name, type_text, physical=None):
        meta = {"physical_type": physical} if physical else {}
        return mt.Column(name=name, type=type_text, nullable=True, meta=meta)

    def make_manifest(nodes, project_name):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={field(n, "unique_id"): n for n in nodes},
        )

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[col("id", "integer")],
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[col("id", "integer"), col("amount", "decimal(12,2)")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/orders.yml",
    )
    manifest = make_manifest([customer, orders], "shop")

    cat_customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        schema="core",
        columns=[col("id", "integer", "INTEGER")],
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            col("id", "integer", "INTEGER"),
            col("amount", "decimal(10,2)", "DECIMAL(10,2)"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    catalog = make_manifest([cat_customer, cat_orders], None)
    return manifest, catalog


def test_ac_plan_014_rebuild_failure_on_fk_drop_raises_plan_error():
    gen = find_gen()
    assert gen is not None, "could not locate the gen directory"
    mt = load_dependency(gen, "manifest-types")
    dialect_core = load_dependency(gen, "dialect-core")

    dialect = make_lake_dialect(dialect_core)
    manifest, catalog = build_inputs(mt)

    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, catalog, dialect, repo_root=str(gen.parent))

    err = excinfo.value
    assert not isinstance(err, dialect_core.UnsupportedOperation)
    assert list(field(err, "messages")) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]