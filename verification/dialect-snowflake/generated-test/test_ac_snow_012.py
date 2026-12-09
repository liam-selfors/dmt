# hotdocs-criterion: sha256:4d41207c4335146973ed9f43797a1668651bae5ffaeec98b6ed1a5856df67e79
"""AC-SNOW-012: a native check added to an existing Snowflake table ends with
ENABLE NOVALIDATE and carries a plan warning; create_table declares it inline
without ENABLE NOVALIDATE."""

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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build():
    # Make sure the dialect (and its dependency chain) is loaded first so the
    # test shares the same manifest_types module and classes.
    d = dialect_snowflake.dialect()
    mt = _load_dependency("manifest-types")
    check = mt.Check(name="ck_t_amount", expression="amount >= 0")
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database="dw",
        schema="core",
        columns=[mt.Column(name="amount", type="bigint")],
        checks=[check],
        original_file_path="models/t.yml",
    )
    unique = mt.KeyConstraint(name="uq_t", columns=["amount"])
    return d, node, check, unique


def test_ac_snow_012_native_check_enable_novalidate_and_warning():
    d, t, ck_t_amount, uq_t = _build()

    added = d.add_constraint(t, "check", ck_t_amount, "native")
    warning_native = d.add_constraint_warning(t, "check", ck_t_amount, "native")
    warning_test = d.add_constraint_warning(t, "check", ck_t_amount, "test")
    warning_unique = d.add_constraint_warning(t, "unique", uq_t, "informational")
    created = d.create_table(t, {"ck_t_amount": "native"})

    assert list(added) == [
        "ALTER TABLE dw.core.t ADD CONSTRAINT ck_t_amount CHECK (amount >= 0) ENABLE NOVALIDATE"
    ]

    assert warning_native == (
        "check ck_t_amount on dw.core.t is added with ENABLE NOVALIDATE: "
        "Snowflake does not check rows already in the table; "
        "run dmt plan --preflight to find them"
    )
    assert warning_test is None
    assert warning_unique is None

    created = list(created)
    assert len(created) >= 1
    assert created[0] == (
        "CREATE TABLE dw.core.t (\n"
        "  amount NUMBER(38,0),\n"
        "  CONSTRAINT ck_t_amount CHECK (amount >= 0)\n"
        ")"
    )
    for statement in created:
        assert "NOVALIDATE" not in statement