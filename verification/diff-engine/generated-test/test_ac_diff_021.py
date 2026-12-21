# hotdocs-criterion: sha256:e87e7d0b4fd933e5975483b9614baa459c434ed07c2c113cc26c00489fc02392
"""AC-DIFF-021: a renamed entity whose physical options changed since the
previous manifest yields one rename_table followed by one rebuild_table."""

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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(mt, catalog=False):
    kwargs = dict(name="order_id", type="bigint", nullable=False)
    if catalog:
        kwargs["meta"] = {"physical_type": "BIGINT"}
    return mt.Column(**kwargs)


def _entity(mt, name, renamed_from, physical):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name=name,
        schema="core",
        columns=[_column(mt)],
        physical=physical,
        renamed_from=renamed_from,
        original_file_path="models/orders.yml",
    )


def _manifest(mt, nodes, project_name, adapter_type):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_021_rename_then_rebuild_on_physical_change():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    dialect = dc.BaseDialect()
    dname = getattr(dialect, "name", None) or "ansi"
    adapter_type = "duckdb"

    desired_entity = _entity(mt, "orders", "was_orders", {dname: {"fillfactor": 70}})
    previous_entity = _entity(mt, "was_orders", None, {dname: {"fillfactor": 90}})

    catalog_table = mt.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        name="was_orders",
        schema="core",
        columns=[_column(mt, catalog=True)],
        original_file_path=None,
    )

    manifest = _manifest(mt, {"entity.shop.orders": desired_entity}, "shop", adapter_type)
    previous = _manifest(mt, {"entity.shop.orders": previous_entity}, "shop", adapter_type)
    catalog = _manifest(mt, {"table.core.was_orders": catalog_table}, None, adapter_type)

    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["rename_table", "rebuild_table"], kinds

    rename, rebuild = changes
    assert field(rename, "detail") == {"from": "was_orders", "to": "orders"}
    assert field(rebuild, "detail")["reason"] == "physical options changed"

    assert list(field(result, "unmanaged")) == []