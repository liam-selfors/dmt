# hotdocs-criterion: sha256:832af77f418cd967ae7f4aa8b96be8189c85a0cb7cefeb983fe83733239db0f0
import importlib.util
import sys
from pathlib import Path

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "manifest_types")


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _fk(name, column, ref_unique_id):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": ref_unique_id,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, fks):
    columns = [_column("id")]
    for fk in fks:
        columns.append(_column(fk["columns"][0]))
    return {
        "unique_id": "entity.s." + name,
        "resource_type": "entity",
        "package": "s",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.s.x": _node(
            "x",
            [
                _fk("fk_x_y", "y_id", "entity.s.y"),
                _fk("fk_x_z", "z_id", "entity.s.z"),
            ],
        ),
        "entity.s.y": _node("y", [_fk("fk_y_x", "x_id", "entity.s.x")]),
        "entity.s.z": _node("z", []),
        "entity.s.v": _node("v", [_fk("fk_v_v", "parent_id", "entity.s.v")]),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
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


def test_ac_graph_004_cyclic_foreign_keys():
    m = _manifest()
    result = dependency_graph.cyclic_foreign_keys(m)
    assert list(result) == [("entity.s.x", "fk_x_y"), ("entity.s.y", "fk_y_x")]