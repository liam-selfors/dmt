# hotdocs-criterion: sha256:dbd1f0406e311a6d55c43ca54f5b7f6d2f356bc9209217da1a976326ddc3492f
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


def _dependency_path(slug, module_name):
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    candidates = [gen]
    repo_gen = Path.cwd() / "gen"
    if repo_gen.is_dir():
        candidates.insert(0, repo_gen)
    for g in candidates:
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot find dependency " + slug)


def _manifest_types():
    module_name = "manifest_types"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if hasattr(existing, "Node") and hasattr(existing, "Column"):
            return existing
    path = _dependency_path("manifest-types", module_name)
    return load_module(str(path), module_name)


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
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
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
    t = _node()

    module_checks = dialect_core.accepted_value_checks(t)
    dialect_checks = dialect_core.BaseDialect().accepted_value_checks(t)

    assert len(module_checks) == 2
    assert len(dialect_checks) == 2

    assert [field(c, "name") for c in module_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]
    assert [field(c, "name") for c in dialect_checks] == [
        "ck_t_group_values",
        "ck_t_kind_values",
    ]

    assert [field(c, "expression") for c in module_checks] == [
        "group IN ('a')",
        "kind IN ('b')",
    ]
    assert [field(c, "expression") for c in dialect_checks] == [
        "\"group\" IN ('a')",
        "kind IN ('b')",
    ]

    statements = dialect_core.BaseDialect().create_table(
        t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}
    )
    create = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(create) == 1
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in create[0]