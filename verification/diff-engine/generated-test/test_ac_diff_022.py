# hotdocs-criterion: sha256:427c894715ea05a8a9b9565325479926ac020c79d46ba7d356473869296763f5
import importlib.util
import sys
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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    path = _dep_path(slug)
    if path is None:
        pytest.skip("dependency " + slug + " not found")
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _fk(columns, ref_unique_id, referenced_columns):
    return {
        "name": "fk_orders_r",
        "columns": columns,
        "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, package, name, schema, columns,
          foreign_keys=None, source_name=None, original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(mt, nodes, project_name):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired(mt):
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders", "core",
        [_column("customer_id", "bigint")],
        foreign_keys=[_fk(["customer_id"], "source.shop.raw.customer", ["id"])],
        original_file_path="models/orders.yml",
    )
    customer = _node(
        "source.shop.raw.customer", "source", "shop", "customer", "raw",
        [_column("id", "bigint")],
        source_name="raw",
        original_file_path="models/sources.yml",
    )
    return _manifest(mt, [orders, customer], "shop")


def _catalog(mt, ref_unique_id):
    orders = _node(
        "table.core.orders", "table", None, "orders", "core",
        [_column("customer_id", "bigint", physical="BIGINT")],
        foreign_keys=[_fk(["CUSTOMER_ID"], ref_unique_id, ["ID"])],
    )
    return _manifest(mt, [orders], None)


MODES = {"entity.shop.orders": {"fk_orders_r": "native"}}


def _run(ref_unique_id):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return diff_engine.diff(
        _desired(mt), _catalog(mt, ref_unique_id), dc.BaseDialect(), MODES
    )


def test_ac_diff_022_matching_fk_yields_no_change():
    result = _run("table.raw.customer")
    changes = list(field(result, "changes"))
    assert changes == []


def test_ac_diff_022_different_referenced_relation_drops_and_adds():
    result = _run("table.raw.client")
    changes = list(field(result, "changes"))
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["add_constraint", "drop_constraint"]
    for c in changes:
        assert str(field(c, "constraint")).lower() == "fk_orders_r"
    drop = next(c for c in changes if field(c, "kind") == "drop_constraint")
    add = next(c for c in changes if field(c, "kind") == "add_constraint")
    assert str(field(drop, "detail")["name"]).lower() == "fk_orders_r"
    assert field(add, "detail")["mode"] == "native"