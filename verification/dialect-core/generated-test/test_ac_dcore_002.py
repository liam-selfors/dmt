# hotdocs-criterion: sha256:7ce3856ae51e118c069234c60bd7eae72e406a2d7a67852b8e3e34b90ff6a731
import importlib.util
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _column(name, type_, nullable=True, accepted_values=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, primary_key=None, unique_keys=None, foreign_keys=None, checks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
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
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_node():
    mt = _load_manifest_types()
    parent = _node(
        "p",
        [_column("id", "bigint", nullable=False)],
        primary_key={"name": "pk_p", "columns": ["id"], "enforcement": "auto"},
    )
    t = _node(
        "t",
        [
            _column("id", "bigint", nullable=False),
            _column("a", "string"),
            _column("p_id", "bigint"),
            _column("status", "string", accepted_values=["a", "b"]),
        ],
        primary_key={"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_t_a", "columns": ["a"], "enforcement": "auto"}],
        foreign_keys=[
            {
                "name": "fk_t_p",
                "columns": ["p_id"],
                "ref_unique_id": "entity.shop.p",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        checks=[{"name": "ck_t_1", "expression": "id >= 0", "enforcement": "auto"}],
    )
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.p": parent, "entity.shop.t": t},
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    return nodes["entity.shop.t"]


def test_resolve_enforcement_resolves_exactly_all_constraints_with_kinds():
    node = _build_node()
    caps = dialect_core.BaseDialect().capabilities

    result = dialect_core.resolve_enforcement(node, caps)

    modes = field(result, "modes")
    kinds = field(result, "kinds")

    expected_names = {"pk_t", "uq_t_a", "fk_t_p", "ck_t_1", "ck_t_status_values"}
    assert set(modes.keys()) == expected_names
    assert len(modes) == 5

    assert dict(kinds) == {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }