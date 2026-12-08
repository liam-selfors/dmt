# hotdocs-criterion: sha256:211f0a2f6a22a800e2b8bb48780e5ee9d8d0a4bc7a73450d955d43732971df22
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_snowflake


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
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


def _node_dict(unique_id, physical):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("amount", "bigint")],
        "primary_key": None,
        "unique_keys": [
            {"name": "uq_t", "columns": ["amount"], "enforcement": "auto"}
        ],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_t_amount", "expression": "amount >= 0", "enforcement": "auto"}
        ],
        "indexes": [],
        "physical": physical,
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _nodes():
    manifest_types = _load_dependency("manifest-types")
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "test-invocation",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "snowflake",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.t": _node_dict(
                    "entity.shop.t", {"snowflake": {"pipe_loaded": True}}
                ),
                "entity.shop.t_plain": _node_dict("entity.shop.t_plain", {}),
            },
        }
    )
    nodes = field(manifest, "nodes")
    return nodes["entity.shop.t"], nodes["entity.shop.t_plain"]


def _is_unsupported(exc):
    names = [cls.__name__ for cls in type(exc).__mro__]
    return "UnsupportedOperation" in names and isinstance(exc, ValueError)


def _assert_pipe_error(call):
    with pytest.raises(Exception) as info:
        call()
    exc = info.value
    assert _is_unsupported(exc), "expected UnsupportedOperation, got " + repr(exc)
    message = str(exc)
    assert (
        "core.t is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded)" in message
    ), message
    assert "enforcement: test" in message, message


def test_ac_snow_013_pipe_loaded_blocks_check_changes_and_rebuild():
    d = dialect_snowflake.dialect()
    p, q = _nodes()
    check = field(p, "checks")[0]
    unique = field(p, "unique_keys")[0]

    _assert_pipe_error(lambda: d.add_constraint(p, "check", check, "native"))
    _assert_pipe_error(lambda: d.drop_constraint(p, "check", "ck_t_amount"))
    _assert_pipe_error(lambda: d.rebuild_table(q, p, {"ck_t_amount": "native"}))

    assert d.add_constraint(p, "unique", unique, "informational") == [
        "ALTER TABLE core.t ADD CONSTRAINT uq_t UNIQUE (amount) NOT ENFORCED"
    ]
    assert d.drop_constraint(q, "check", "ck_t_amount") == [
        "ALTER TABLE core.t DROP CONSTRAINT ck_t_amount"
    ]

    assert d.validate_physical({"pipe_loaded": True}) == []
    messages = d.validate_physical({"pipe_loaded": "yes"})
    assert len(messages) == 1, messages
    assert "pipe_loaded" in messages[0]

    statements = d.create_table(p, {"ck_t_amount": "native"})
    assert statements[0].endswith(")"), statements[0]