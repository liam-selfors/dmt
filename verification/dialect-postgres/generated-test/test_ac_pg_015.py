# hotdocs-criterion: sha256:147cd1c1c1356808942ac59349059c17646a1a91a863112176e097c19a9e69c3
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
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


def _node(physical):
    mt = _manifest_types()
    column = mt.Column(
        name="id",
        type="bigint",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    return mt.Node(
        unique_id="entity.core.t",
        resource_type="entity",
        package="core",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical=physical,
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


TABLESPACE_MSG = "tablespace must be a name"
FILLFACTOR_MSG = "fillfactor must be an integer between 10 and 100"
UNLOGGED_MSG = "unlogged must be a boolean"


@pytest.mark.parametrize(
    "options, expected",
    [
        ({"tablespace": ""}, TABLESPACE_MSG),
        ({"tablespace": 3}, TABLESPACE_MSG),
        ({"fillfactor": True}, FILLFACTOR_MSG),
        ({"fillfactor": 9}, FILLFACTOR_MSG),
        ({"fillfactor": 101}, FILLFACTOR_MSG),
        ({"unlogged": 1}, UNLOGGED_MSG),
    ],
)
def test_invalid_physical_options_return_one_message(options, expected):
    d = dialect_postgres.dialect()
    _node({})
    messages = d.validate_physical(options)
    assert list(messages) == [expected]


@pytest.mark.parametrize(
    "options",
    [
        {"unlogged": False},
        {"fillfactor": 10},
        {"fillfactor": 100},
    ],
)
def test_valid_physical_options_return_no_messages(options):
    d = dialect_postgres.dialect()
    _node({})
    assert list(d.validate_physical(options)) == []


def test_create_table_unlogged_false_renders_plain_create_table():
    d = dialect_postgres.dialect()
    node = _node({"postgres": {"unlogged": False}})
    statements = d.create_table(node, {})
    assert len(statements) >= 1
    assert statements[0].startswith("CREATE TABLE core.t (")