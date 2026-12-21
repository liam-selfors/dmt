# hotdocs-criterion: sha256:361972defdf2fbdd14ab0e32dc182b9171c4a706a837a9024ed4bd93b88ae674
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    for start in (Path(os.getcwd()).resolve(), Path(__file__).resolve()):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    for value in vars(diff_engine).values():
        if getattr(value, "__name__", None) == module_name and hasattr(value, "__file__"):
            return value
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _mt():
    return _dep("manifest-types")


def _dc():
    return _dep("dialect-core")


def column(name, type_, *, nullable=True, default=None, identity=False, meta=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": default,
        "identity": identity, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta or {}, "renamed_from": None,
    }


def node(unique_id, resource_type, schema, name, columns, *, package="shop",
         source_name=None, foreign_keys=None, original_file_path="models/orders.yml"):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": schema, "source_name": source_name,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": original_file_path,
    }


def fk(name, columns, ref, ref_cols, enforcement):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref,
        "referenced_columns": ref_cols, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one", "optional": False,
        "enforcement": enforcement,
    }


def manifest(project_name, nodes):
    mt = _mt()
    try:
        version = mt.dmt_version()
    except Exception:
        version = "0.0.0"
    return mt.manifest_from_dict({
        "metadata": {"dmt_schema_version": 1, "dmt_version": version,
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def desired_manifest():
    orders = node(
        "entity.shop.orders", "entity", "core", "orders",
        [column("id", "integer", nullable=False),
         column("customer_id", "bigint", nullable=False)],
        foreign_keys=[fk("fk_orders_r", ["customer_id"], "source.shop.raw.customer",
                         ["id"], "native")],
    )
    customer = node(
        "source.shop.raw.customer", "source", "raw", "customer",
        [column("id", "bigint", nullable=False)],
        source_name="raw", original_file_path="models/sources.yml",
    )
    return manifest("shop", [orders, customer])


def catalog_manifest(ref_unique_id, *, id_identity=False, id_default=None):
    orders = node(
        "table.core.orders", "table", "core", "orders",
        [column("id", "integer", nullable=False, identity=id_identity,
                default=id_default, meta={"physical_type": "INTEGER"}),
         column("customer_id", "bigint", nullable=False,
                meta={"physical_type": "BIGINT"})],
        package=None,
        foreign_keys=[fk("fk_orders_r", ["CUSTOMER_ID"], ref_unique_id, ["ID"], "auto")],
        original_file_path=None,
    )
    return manifest(None, [orders])


MODES = {"entity.shop.orders": {"fk_orders_r": "native"}}


def test_ac_diff_022_fk_to_source_matches_catalog():
    result = diff_engine.diff(desired_manifest(), catalog_manifest("table.raw.customer"),
                              _dc().BaseDialect(), MODES)
    assert list(field(result, "changes")) == []


def test_ac_diff_022_fk_to_other_table_is_replaced():
    result = diff_engine.diff(desired_manifest(), catalog_manifest("table.raw.client"),
                              _dc().BaseDialect(), MODES)
    changes = list(field(result, "changes"))
    assert len(changes) == 2
    assert sorted(field(c, "kind") for c in changes) == ["add_constraint", "drop_constraint"]
    for c in changes:
        assert field(c, "constraint") == "fk_orders_r"


def test_ac_diff_022_identity_difference_warns_without_change():
    result = diff_engine.diff(
        desired_manifest(),
        catalog_manifest("table.raw.customer", id_identity=True, id_default="nextval('s')"),
        _dc().BaseDialect(), MODES,
    )
    assert list(field(result, "changes")) == []
    assert "cannot change identity of core.orders.id" in list(field(result, "warnings"))