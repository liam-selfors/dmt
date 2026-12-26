# hotdocs-criterion: sha256:3be65273ef078d047bf67f5ef1fe3ac2a5e7c40a47ac48a4b9ef463406e9f1d5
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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="group", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=["a"], meta={}, renamed_from=None),
        mt.Column(name="kind", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=["b"], meta={}, renamed_from=None),
    ]
    return mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop",
        name="t", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=columns, primary_key=None, unique_keys=[], foreign_keys=[],
        checks=[], indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_dcore_019_accepted_value_checks_quoting():
    t = _node()

    module_checks = dialect_core.accepted_value_checks(t)
    assert [field(c, "name") for c in module_checks] == [
        "ck_t_group_values", "ck_t_kind_values"]
    assert [field(c, "expression") for c in module_checks] == [
        "group IN ('a')", "kind IN ('b')"]

    dialect = dialect_core.BaseDialect()
    dialect_checks = dialect.accepted_value_checks(t)
    assert [field(c, "name") for c in dialect_checks] == [
        "ck_t_group_values", "ck_t_kind_values"]
    assert [field(c, "expression") for c in dialect_checks] == [
        "\"group\" IN ('a')", "kind IN ('b')"]

    statements = dialect_core.BaseDialect().create_table(
        t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"})
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    assert "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))" in creates[0]