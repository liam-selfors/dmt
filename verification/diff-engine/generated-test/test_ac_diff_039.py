# hotdocs-criterion: sha256:e0d51958c53a086048da9376c981f358d62085e171769af0f4168f759140ea13
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_diff_039_exact_case_name_wins_and_other_case_is_dropped():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    def cols():
        return [
            mt.Column(name="id", type="integer"),
            mt.Column(name="x", type="integer"),
        ]

    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=cols(),
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_x", columns=["x"])],
        checks=[mt.Check(name="ck_x", expression="x > 1")],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )

    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=cols(),
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        unique_keys=[
            mt.KeyConstraint(name="UQ_X", columns=["x"]),
            mt.KeyConstraint(name="uq_x", columns=["x"]),
        ],
        checks=[
            mt.Check(name="CK_X", expression="x > 0"),
            mt.Check(name="ck_x", expression="x > 1"),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )

    dialect = dc.BaseDialect()
    assert dialect.capabilities.constraint_names is True

    modes = {"entity.shop.t": {"pk_t": "native", "uq_x": "native", "ck_x": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=None)
    changes = list(field(result, "changes"))

    summary = [
        (
            field(c, "kind"),
            field(c, "constraint_kind"),
            field(c, "constraint"),
            field(c, "detail").get("name"),
        )
        for c in changes
    ]
    assert summary == [
        ("drop_constraint", "check", "CK_X", "CK_X"),
        ("drop_constraint", "unique", "UQ_X", "UQ_X"),
    ], summary
    for c in changes:
        assert field(c, "relation_key") == "core.t"
        assert field(c, "classification") == "safe"