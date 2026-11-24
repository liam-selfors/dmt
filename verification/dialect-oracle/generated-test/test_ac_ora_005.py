# hotdocs-criterion: sha256:a35866337d1d6afcd39fdf29568fe2abf0b41edccd779c7f525bdeaf3d4c8d98
import importlib.util
import os
import sys
from pathlib import Path

import dialect_oracle


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types_path():
    gen = next(p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    if flat.is_file():
        return flat
    return base / "manifest_types" / "__init__.py"


def _manifest_types():
    path = _manifest_types_path().resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "manifest_types")


def _make_node(mt):
    column = mt.Column(name="id", type="bigint")
    return mt.Node(
        unique_id="entity.core.t",
        resource_type="entity",
        package="core",
        name="t",
        schema="core",
        columns=[column],
        physical={"oracle": {"tablespace": "users", "compress": True, "pctfree": 10}},
        original_file_path="models/t.yml",
    )


def test_ac_ora_005_physical_options_render_and_validate():
    d = dialect_oracle.dialect()
    mt = _manifest_types()
    node = _make_node(mt)

    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    assert statements
    create = next(s for s in statements if s.startswith("CREATE TABLE"))
    assert create.endswith(") PCTFREE 10 COMPRESS TABLESPACE users"), create

    messages = d.validate_physical({"pctfree": 100, "colour": 1})
    assert isinstance(messages, list)
    assert len(messages) == 2, messages
    texts = [str(m) for m in messages]
    assert any("pctfree" in t for t in texts), texts
    assert any("colour" in t for t in texts), texts
    pctfree_msgs = [t for t in texts if "pctfree" in t]
    colour_msgs = [t for t in texts if "colour" in t]
    assert pctfree_msgs != colour_msgs
    assert any(t.startswith("pctfree must be ") for t in texts), texts
    assert "unknown physical option colour" in texts, texts