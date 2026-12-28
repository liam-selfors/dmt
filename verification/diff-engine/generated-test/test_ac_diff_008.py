# hotdocs-criterion: sha256:b6742f0a47e1d2d4f5d4d4357eedecf239d65347911595eca513e09d6722e03f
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    here = Path(diff_engine.__file__).resolve()
    candidates = []
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p / slug)
    for p in here.parents:
        candidates.append(p / "gen" / slug)
    candidates.append(Path(os.getcwd()) / "gen" / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot find dependency " + slug)


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_dialect(dc):
    class FakeDuckdb(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="duckdb",
                drop_constraint=True)

    return FakeDuckdb()


def test_ac_diff_008_test_mode_fk_and_stray_unique_are_dropped():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    def col(name):
        return mt.Column(name=name, type="integer", nullable=True,
                         default=None, identity=False, description="")

    def entity(name, columns, **kw):
        return mt.Node(
            unique_id="entity.shop." + name, resource_type="entity",
            package="shop", name=name, database=None, schema="core",
            source_name=None, description="", columns=columns,
            original_file_path="models/" + name + ".yml", **kw)

    def table(name, columns, **kw):
        return mt.Node(
            unique_id="table.core." + name, resource_type="table",
            package=None, name=name, database=None, schema="core",
            source_name=None, description="", columns=columns,
            original_file_path=None, **kw)

    def manifest_of(nodes, project_name):
        return mt.Manifest(
            metadata=mt.new_metadata(), project_name=project_name,
            target_name="dev", adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={n.unique_id: n for n in nodes})

    customer = entity(
        "customer", [col("customer_id")],
        primary_key=mt.KeyConstraint(name="pk_c", columns=["customer_id"],
                                     enforcement="auto"))
    orders = entity(
        "orders", [col("order_id"), col("customer_id"), col("code")],
        foreign_keys=[mt.ForeignKey(
            name="fk_o_c", columns=["customer_id"],
            ref_unique_id="entity.shop.customer",
            referenced_columns=["customer_id"], enforcement="test")])
    manifest = manifest_of([customer, orders], "shop")

    cat_customer = table(
        "customer", [col("customer_id")],
        primary_key=mt.KeyConstraint(name="pk_c", columns=["customer_id"],
                                     enforcement="auto"))
    cat_orders = table(
        "orders", [col("order_id"), col("customer_id"), col("code")],
        foreign_keys=[mt.ForeignKey(
            name="o_c_fkey", columns=["customer_id"],
            ref_unique_id="table.core.customer",
            referenced_columns=["customer_id"])],
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"],
                                      enforcement="auto")])
    catalog = manifest_of([cat_customer, cat_orders], None)

    modes = {
        "entity.shop.customer": {"pk_c": "native"},
        "entity.shop.orders": {"fk_o_c": "test"},
    }

    result = diff_engine.diff(manifest, catalog, _make_dialect(dc), modes)
    changes = list(field(result, "changes"))

    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    dropped = sorted(field(c, "constraint") for c in drops)
    assert dropped == ["o_c_fkey", "stray"], changes
    for c in drops:
        assert field(c, "relation_key") == "core.orders"
        assert field(c, "detail")["name"] == field(c, "constraint")
    kinds = {field(c, "constraint"): field(c, "constraint_kind") for c in drops}
    assert kinds["o_c_fkey"] == "foreign_key"
    assert kinds["stray"] == "unique"

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert adds == [], changes