# hotdocs-criterion: sha256:ab806039f9844331c5a6f565135d389beddcb4f225e95e9ada98e1f0b6105668
"""AC-PG-006: PostgreSQL physical options are validated and rendered by create_table."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_postgres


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


GOOD_OPTIONS = {"unlogged": True, "fillfactor": 70, "tablespace": "fast"}
BAD_OPTIONS = {"unlogged": "yes", "fillfactor": 5, "colour": 1}


def _node(mt):
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint")],
        physical={"postgres": dict(GOOD_OPTIONS)},
        original_file_path=None,
    )


def test_valid_options_validate_clean():
    d = dialect_postgres.dialect()
    assert d.validate_physical(dict(GOOD_OPTIONS)) == []


def test_create_table_renders_physical_options():
    mt = _manifest_types()
    d = dialect_postgres.dialect()
    node = _node(mt)
    stmts = d.create_table(node, {})
    assert isinstance(stmts, list) and stmts
    first = stmts[0]
    assert first.startswith("CREATE UNLOGGED TABLE core.t ("), first
    assert first.endswith(") WITH (fillfactor=70) TABLESPACE fast"), first


def test_invalid_options_report_three_problems():
    d = dialect_postgres.dialect()
    messages = d.validate_physical(dict(BAD_OPTIONS))
    assert len(messages) == 3, messages
    for word in ("unlogged", "fillfactor", "colour"):
        assert any(word in str(m) for m in messages), (word, messages)