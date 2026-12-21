# hotdocs-criterion: sha256:4ff4fd89c99270a6b5321362de1d3c2305bf97d657afb0b19b4601d009f0972d
import importlib.util
import os
import sys
from pathlib import Path

import dialect_snowflake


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
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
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


def _node(mt):
    return mt.Node(
        unique_id="entity.core.t",
        resource_type="entity",
        package="core",
        name="t",
        database="dw",
        schema="core",
        columns=[mt.Column(name="amount", type="bigint")],
        checks=[mt.Check(name="ck_t_amount", expression="amount >= 0")],
        original_file_path="models/t.yml",
    )


def test_ac_snow_012_native_check_enable_novalidate_and_warning():
    d = dialect_snowflake.dialect()
    mt = _manifest_types()
    t = _node(mt)
    ck = t.checks[0]
    uq = mt.KeyConstraint(name="uq_t", columns=["amount"])

    added = d.add_constraint(t, "check", ck, "native")
    assert list(added) == [
        "ALTER TABLE dw.core.t ADD CONSTRAINT ck_t_amount CHECK (amount >= 0) ENABLE NOVALIDATE"
    ]

    w1 = d.add_constraint_warning(t, "check", ck, "native")
    w2 = d.add_constraint_warning(t, "check", ck, "test")
    w3 = d.add_constraint_warning(t, "unique", uq, "informational")
    assert w1 == (
        "check ck_t_amount on dw.core.t is added with ENABLE NOVALIDATE: "
        "Snowflake does not check rows already in the table; "
        "run dmt plan --preflight to find them"
    )
    assert w2 is None
    assert w3 is None

    stmts = list(d.create_table(t, {"ck_t_amount": "native"}))
    assert len(stmts) >= 1
    assert stmts[0] == (
        "CREATE TABLE dw.core.t (\n"
        "  amount NUMBER(38,0),\n"
        "  CONSTRAINT ck_t_amount CHECK (amount >= 0)\n"
        ")"
    )
    for s in stmts:
        assert "NOVALIDATE" not in s