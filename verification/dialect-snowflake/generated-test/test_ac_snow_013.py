# hotdocs-criterion: sha256:52d4aa59727eb65ec334e08ce30578a1a6382552dcae807f56cda2a1d4948a5c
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


def _manifest_types():
    gen = next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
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


MESSAGE_PART_1 = "core.t is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded)"
MESSAGE_PART_2 = "enforcement: test"


def _make_node(mt, physical):
    check = mt.Check(name="ck_t_amount", expression="amount >= 0")
    unique = mt.KeyConstraint(name="uq_t", columns=["amount"])
    column = mt.Column(name="amount", type="bigint")
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[column],
        unique_keys=[unique],
        checks=[check],
        physical=physical,
        original_file_path="models/t.yml",
    )
    return node, check, unique


def _assert_unsupported(callable_):
    with pytest.raises(Exception) as excinfo:
        callable_()
    exc = excinfo.value
    assert type(exc).__name__ == "UnsupportedOperation" or any(
        cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__
    ), "expected UnsupportedOperation, got " + repr(exc)
    assert isinstance(exc, ValueError)
    message = str(exc)
    assert MESSAGE_PART_1 in message, message
    assert MESSAGE_PART_2 in message, message


def test_ac_snow_013_pipe_loaded_blocks_check_changes_and_rebuild():
    mt = _manifest_types()
    d = dialect_snowflake.dialect()

    p, ck_p, uq_p = _make_node(mt, {"snowflake": {"pipe_loaded": True}})
    q, ck_q, uq_q = _make_node(mt, {})

    # The first three raise UnsupportedOperation with the documented message.
    _assert_unsupported(lambda: d.add_constraint(p, "check", ck_p, "native"))
    _assert_unsupported(lambda: d.drop_constraint(p, "check", "ck_t_amount"))
    _assert_unsupported(lambda: d.rebuild_table(q, p, {"ck_t_amount": "native"}))

    # Other kinds on a pipe_loaded node are unaffected.
    assert list(d.add_constraint(p, "unique", uq_p, "informational")) == [
        "ALTER TABLE core.t ADD CONSTRAINT uq_t UNIQUE (amount) NOT ENFORCED"
    ]

    # A node without pipe_loaded is unaffected.
    assert list(d.drop_constraint(q, "check", "ck_t_amount")) == [
        "ALTER TABLE core.t DROP CONSTRAINT ck_t_amount"
    ]

    # validate_physical accepts a boolean pipe_loaded and rejects a non-boolean.
    assert list(d.validate_physical({"pipe_loaded": True})) == []
    messages = list(d.validate_physical({"pipe_loaded": "yes"}))
    assert len(messages) == 1, messages
    assert "pipe_loaded" in messages[0]

    # pipe_loaded renders nothing in CREATE TABLE.
    statements = list(d.create_table(p, {"ck_t_amount": "native"}))
    assert statements, statements
    assert statements[0].endswith(")"), statements[0]