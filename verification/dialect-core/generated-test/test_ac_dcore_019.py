# hotdocs-criterion: sha256:f5b2288f2ab615f5b9a48d6702e1dae398851f17df6c354d872055bb4a71abd8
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
        database=None,
        schema="core",
        columns=columns,
    )


def _pairs(checks):
    return [(field(c, "name"), field(c, "expression")) for c in checks]


def test_ac_dcore_019_module_checks_unquoted():
    t = _node()
    checks = dialect_core.accepted_value_checks(t)
    assert _pairs(checks) == [
        ("ck_t_group_values", "group IN ('a')"),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]


def test_ac_dcore_019_dialect_checks_quote_reserved():
    t = _node()
    checks = dialect_core.BaseDialect().accepted_value_checks(t)
    assert _pairs(checks) == [
        ("ck_t_group_values", "\"group\" IN ('a')"),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]


def test_ac_dcore_019_create_table_uses_quoted_check():
    t = _node()
    stmts = dialect_core.BaseDialect().create_table(
        t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    creates = [s for s in stmts if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, stmts
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in creates[0], creates[0]