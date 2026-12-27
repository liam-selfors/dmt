# hotdocs-criterion: sha256:f254d0f5be22e60b37c5a48894bcc9da97e5167773b700f314916ef2dfcc8872
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.samefile(Path(existing.__file__).resolve(), path.resolve()):
                return existing
        except OSError:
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


def _node(mt):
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


def test_ac_dcore_019_accepted_value_checks_quote_through_dialect():
    mt = _manifest_types()
    t = _node(mt)

    module_checks = dialect_core.accepted_value_checks(t)
    dialect_checks = dialect_core.BaseDialect().accepted_value_checks(t)

    assert [field(c, "expression") for c in module_checks] == [
        "group IN ('a')",
        "kind IN ('b')",
    ]
    assert [field(c, "expression") for c in dialect_checks] == [
        '"group" IN (\'a\')',
        "kind IN ('b')",
    ]
    expected_names = ["ck_t_group_values", "ck_t_kind_values"]
    assert [field(c, "name") for c in module_checks] == expected_names
    assert [field(c, "name") for c in dialect_checks] == expected_names

    statements = dialect_core.BaseDialect().create_table(
        t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    create = next(s for s in statements if s.startswith("CREATE TABLE"))
    assert 'CONSTRAINT ck_t_group_values CHECK ("group" IN (\'a\'))' in create