# hotdocs-criterion: sha256:e56a5df3356f0b2f52837a8301b3fe2f50dde2acd1269e449ac50736ffebc0d0
import importlib.util
import os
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


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


def _column(mt, name, type_, accepted_values):
    return mt.Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta={},
        renamed_from=None,
    )


def _node():
    mt = _manifest_types()
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            _column(mt, "id", "bigint", None),
            _column(mt, "group", "string", ["a"]),
            _column(mt, "kind", "string", ["b"]),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_dcore_019_accepted_value_checks_quote_reserved_column():
    node = _node()

    module_checks = list(dialect_core.accepted_value_checks(node))
    assert [field(c, "name") for c in module_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]
    assert [field(c, "expression") for c in module_checks] == [
        "group IN ('a')",
        "kind IN ('b')",
    ]

    dialect_checks = list(dialect_core.BaseDialect().accepted_value_checks(node))
    assert [field(c, "name") for c in dialect_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]
    assert [field(c, "expression") for c in dialect_checks] == [
        "\"group\" IN ('a')",
        "kind IN ('b')",
    ]

    statements = dialect_core.BaseDialect().create_table(
        _node(), {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in creates[0]