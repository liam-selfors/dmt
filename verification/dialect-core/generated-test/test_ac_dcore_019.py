# hotdocs-criterion: sha256:b6dd1160cc137bcfc9988a38414bf4ea43cbb9712de768394d45fc79c52d82ff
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint"),
        mt.Column(name="group", type="string", accepted_values=["a"]),
        mt.Column(name="kind", type="string", accepted_values=["b"]),
    ]
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        columns=columns,
    )


def test_ac_dcore_019_accepted_value_checks_quote_names():
    node = _node()

    module_checks = dialect_core.accepted_value_checks(node)
    dialect_checks = dialect_core.BaseDialect().accepted_value_checks(node)

    assert [field(c, "expression") for c in module_checks] == [
        "group IN ('a')",
        "kind IN ('b')",
    ]
    assert [field(c, "expression") for c in dialect_checks] == [
        "\"group\" IN ('a')",
        "kind IN ('b')",
    ]
    assert [field(c, "name") for c in module_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]
    assert [field(c, "name") for c in dialect_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]

    statements = dialect_core.BaseDialect().create_table(
        node, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    create = next(s for s in statements if s.startswith("CREATE TABLE"))
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in create