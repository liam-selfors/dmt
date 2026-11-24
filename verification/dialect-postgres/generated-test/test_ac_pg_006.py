# hotdocs-criterion: sha256:9c43fa5354b02ade897c42581a1f4329bd5ebef0cb1b9a5260e5a3d21f33db47
import importlib.util
import os
import sys
from pathlib import Path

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
    gen = next(p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(options):
    mt = _manifest_types()
    col = mt.Column(name="id", type="bigint")
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[col],
        physical={"postgres": dict(options)},
        original_file_path="models/t.yml",
    )


def test_ac_pg_006_valid_options_validate_and_render():
    options = {"unlogged": True, "fillfactor": 70, "tablespace": "fast"}
    d = dialect_postgres.dialect()
    assert list(d.validate_physical(dict(options))) == []

    node = _node(options)
    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    assert len(statements) >= 1
    first = statements[0]
    assert first.startswith("CREATE UNLOGGED TABLE core.t ("), first
    assert first.endswith(") WITH (fillfactor=70) TABLESPACE fast"), first


def test_ac_pg_006_invalid_options_return_three_messages():
    options = {"unlogged": "yes", "fillfactor": 5, "colour": 1}
    d = dialect_postgres.dialect()
    messages = list(d.validate_physical(dict(options)))
    assert len(messages) == 3, messages
    for word in ("unlogged", "fillfactor", "colour"):
        hits = [m for m in messages if word in str(m)]
        assert len(hits) == 1, (word, messages)
    assert any("unknown physical option colour" in str(m) for m in messages), messages
    assert any("unlogged must be a boolean" in str(m) for m in messages), messages
    assert any(
        "fillfactor must be an integer between 10 and 100" in str(m) for m in messages
    ), messages