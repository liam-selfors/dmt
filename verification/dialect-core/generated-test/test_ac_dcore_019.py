# hotdocs-criterion: sha256:ecdc77ad5bed84b8f246860fa1d775a9525f0bb25d406fa5796f9f73ef2b056f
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
    here = Path(dialect_core.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
        original_file_path="models/t.yml",
    )


def _summary(checks):
    return [(field(c, "name"), field(c, "expression")) for c in checks]


def test_ac_dcore_019_module_checks_unquoted():
    t = _node()
    checks = dialect_core.accepted_value_checks(t)
    assert _summary(checks) == [
        ("ck_t_group_values", "group IN ('a')"),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]


def test_ac_dcore_019_dialect_checks_quoted():
    t = _node()
    checks = dialect_core.BaseDialect().accepted_value_checks(t)
    assert _summary(checks) == [
        ("ck_t_group_values", "\"group\" IN ('a')"),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]


def test_ac_dcore_019_create_table_uses_quoted_check():
    t = _node()
    statements = dialect_core.BaseDialect().create_table(
        t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in creates[0]