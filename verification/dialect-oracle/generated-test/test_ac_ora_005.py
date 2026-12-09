# hotdocs-criterion: sha256:137148b5097b2401acd1096ca363730927fd416b493f5a0a05a3a3b648ccf054
import importlib.util
import os
import sys
from pathlib import Path

import dialect_oracle


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _manifest_types()
    col = mt.Column(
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
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[col],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={"oracle": {"tablespace": "users", "compress": True, "pctfree": 10}},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_ora_005_physical_options_render_and_validate():
    d = dialect_oracle.dialect()
    node = _node()

    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    create = creates[0]
    assert create.endswith(") PCTFREE 10 COMPRESS TABLESPACE users"), repr(create)

    messages = d.validate_physical({"pctfree": 100, "colour": 1})
    messages = list(messages)
    assert len(messages) == 2, messages
    assert any("pctfree" in m for m in messages), messages
    assert any("colour" in m for m in messages), messages
    assert "unknown physical option colour" in messages, messages
    assert any(m.startswith("pctfree must be ") for m in messages), messages