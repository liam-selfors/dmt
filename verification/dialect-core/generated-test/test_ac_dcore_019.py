# hotdocs-criterion: sha256:2c525de48fd3fa3aa5d4c2ad2b25ad505c7d8ecb1b08ad8877a51b330ac616f0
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


def _gen_dir():
    return next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    gen = _gen_dir()
    candidates = []
    repo_root = gen.parent
    base = repo_root / "gen" / "manifest-types"
    candidates.append(base / "manifest_types.py")
    candidates.append(base / "manifest_types" / "__init__.py")
    path = next((c for c in candidates if c.is_file()), None)
    assert path is not None, "manifest-types module not found under " + str(base)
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


def test_ac_dcore_019_accepted_value_checks_quote_reserved_names():
    node = _node()

    module_checks = dialect_core.accepted_value_checks(node)
    assert _pairs(module_checks) == [
        ("ck_t_group_values", "group IN ('a')"),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]

    dialect = dialect_core.BaseDialect()
    dialect_checks = dialect.accepted_value_checks(node)
    assert _pairs(dialect_checks) == [
        ("ck_t_group_values", '"group" IN (\'a\')'),
        ("ck_t_kind_values", "kind IN ('b')"),
    ]

    statements = dialect_core.BaseDialect().create_table(
        node, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    create = next(s for s in statements if s.startswith("CREATE TABLE"))
    assert 'CONSTRAINT ck_t_group_values CHECK ("group" IN (\'a\'))' in create