# hotdocs-criterion: sha256:9ac9fd46f47f40e1d8e5127afe41ed6335f4005acfee839851be2e09cd677c5b
import importlib.util
import os
import sys
from pathlib import Path

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["x_id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, name, foreign_keys, source_name=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "s",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id"), _column("x_id")],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.s.a": _node(
            "entity.s.a", "entity", "a", [_fk("fk_a_c", "entity.s.c")]
        ),
        "entity.s.b": _node("entity.s.b", "entity", "b", []),
        "entity.s.c": _node(
            "entity.s.c", "entity", "c", [_fk("fk_c_t", "source.s.erp.t")]
        ),
        "entity.s.d": _node(
            "entity.s.d",
            "entity",
            "d",
            [_fk("fk_d_a", "entity.s.a"), _fk("fk_d_b", "entity.s.b")],
        ),
        "source.s.erp.t": _node(
            "source.s.erp.t", "source", "t", [], source_name="erp"
        ),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _as_id(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_ac_graph_002_deploy_order_topological_with_smallest_id_tiebreak():
    manifest = _build_manifest()
    result = dependency_graph.deploy_order(manifest)
    ids = [_as_id(x) for x in result]
    assert ids == ["entity.s.b", "entity.s.c", "entity.s.a", "entity.s.d"]