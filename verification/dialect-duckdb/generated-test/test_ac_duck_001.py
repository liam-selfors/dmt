# hotdocs-criterion: sha256:cfa5489c3d72c791408b0e68ed915afb5e372f77e3ad8a64ba26822216d54fa5
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=True):
    return {"name": name, "type": type_text, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, primary_key=None, foreign_keys=None, checks=None):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": foreign_keys or [], "checks": checks or [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/" + name + ".yml"}


def _build_manifest(manifest_types):
    p = _node("p", [_column("p_id", "bigint", False)],
              primary_key={"name": "pk_p", "columns": ["p_id"], "enforcement": "auto"})
    t = _node(
        "t",
        [_column("id", "bigint", False), _column("p_id", "bigint"), _column("amount", "integer")],
        primary_key={"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{"name": "fk_t_p", "columns": ["p_id"], "ref_unique_id": "entity.shop.p",
                       "referenced_columns": ["p_id"], "on_delete": "no_action",
                       "on_update": "no_action", "cardinality": "many_to_one",
                       "optional": False, "enforcement": "auto"}],
        checks=[{"name": "ck_t_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    d = {"metadata": manifest_types.new_metadata(), "project_name": "shop",
         "target_name": "dev", "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.p": p, "entity.shop.t": t}}
    return manifest_types.manifest_from_dict(d)


def _is_unsupported(exc):
    return any(c.__name__ == "UnsupportedOperation" for c in type(exc).__mro__)


def _plain(value):
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


BASE = {
    "dialect": "ansi",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "native", "check": "native"},
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "fk_actions": True, "transactional_ddl": True, "indexes": True,
    "identity": True, "comments": True, "grants": True, "rename_column": True,
    "rename_table": True, "alter_type": True, "constraint_names": True,
    "drop_constraint": True, "index_blocks_alter": False,
    "max_identifier_length": 63,
}


def _expected_caps():
    expected = dict(BASE)
    expected.update({
        "dialect": "duckdb",
        "modes": {"primary_key": ["native"], "unique": ["native"],
                  "foreign_key": ["native"], "check": ["native"]},
        "defaults": {"primary_key": "native", "unique": "native",
                     "foreign_key": "test", "check": "native"},
        "alter_add": {"primary_key": True, "unique": True,
                      "foreign_key": False, "check": False},
        "fk_actions": False,
        "grants": False,
        "constraint_names": False,
        "drop_constraint": False,
        "index_blocks_alter": True,
        "max_identifier_length": 255,
    })
    return expected


def test_ac_duck_001():
    d = dialect_duckdb.dialect()
    assert field(d, "name") == "duckdb"
    assert field(d, "variant") is None

    dialect_core = load_dep("dialect-core")
    manifest_types = load_dep("manifest-types")

    manifest = _build_manifest(manifest_types)
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]

    caps = field(d, "capabilities")
    resolved = dialect_core.resolve_enforcement(node, caps)
    modes = field(resolved, "modes")
    assert modes["pk_t"] == "native"
    assert modes["fk_t_p"] == "test"
    assert modes["ck_t_1"] == "native"

    d.bind(manifest)
    fk = field(node, "foreign_keys")[0]
    with pytest.raises(Exception) as excinfo:
        d.add_constraint(node, "foreign_key", fk, "native")
    assert _is_unsupported(excinfo.value), repr(excinfo.value)

    with pytest.raises(Exception) as excinfo2:
        d.drop_constraint(node, "foreign_key", "fk_t_p")
    assert _is_unsupported(excinfo2.value), repr(excinfo2.value)

    expected = _expected_caps()
    for name, value in expected.items():
        assert _plain(field(caps, name)) == value, name

    # Explicitly listed in the criterion
    assert _plain(field(caps, "inline")) == {"primary_key": True, "unique": True,
                                              "foreign_key": True, "check": True}
    assert _plain(field(caps, "alter_add"))["check"] is False
    assert field(caps, "transactional_ddl") is True
    assert field(caps, "indexes") is True
    assert field(caps, "identity") is True
    assert field(caps, "comments") is True
    assert field(caps, "rename_column") is True
    assert field(caps, "rename_table") is True
    assert field(caps, "alter_type") is True
    assert field(caps, "grants") is False
    assert field(caps, "constraint_names") is False
    assert field(caps, "drop_constraint") is False
    assert field(caps, "index_blocks_alter") is True
    assert field(caps, "max_identifier_length") == 255