# hotdocs-criterion: sha256:49abf142175ba66e27559d48433f62ff9eb9a527af9aee9cd42e28827accaaf6
"""AC-DIFF-015: with constraint_names false, checks are matched by equivalent
expression; double quotes inside a string literal are kept, so a check whose
literal differs only by those quotes is not equivalent."""

import copy
import dataclasses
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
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


def _dialect(dialect_core):
    d = dialect_core.BaseDialect(quoting=False)
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        new_caps = dataclasses.replace(caps, constraint_names=False)
    else:
        new_caps = copy.deepcopy(caps)
        if isinstance(new_caps, dict):
            new_caps["constraint_names"] = False
        else:
            new_caps.constraint_names = False
    # Instance attribute only: never mutate a shared capabilities object.
    d.capabilities = new_caps
    return d


QUARTER_EXPR = "quarter IN (1, 2, 3, 4)"
LABEL_EXPR = "label <> 'say \"hi\"'"
CAT_QUARTER_EXPR = '("quarter" IN (1, 2, 3, 4))'
CAT_LABEL_EXPR = "(label <> 'say hi')"


def _build(mt):
    desired_node = mt.Node(
        unique_id="entity.shop.dim_date",
        resource_type="entity",
        package="shop",
        name="dim_date",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=True),
            mt.Column(name="label", type="string", nullable=True),
        ],
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression=QUARTER_EXPR, enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression=LABEL_EXPR, enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    catalog_node = mt.Node(
        unique_id="table.core.dim_date",
        resource_type="table",
        package=None,
        name="dim_date",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=True),
            mt.Column(name="label", type="string", nullable=True),
        ],
        checks=[
            mt.Check(name="dim_date_quarter_check", expression=CAT_QUARTER_EXPR, enforcement="auto"),
            mt.Check(name="dim_date_label_check", expression=CAT_LABEL_EXPR, enforcement="auto"),
        ],
        original_file_path=None,
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.dim_date": desired_node},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.dim_date": catalog_node},
    )
    return manifest, catalog


def test_ac_diff_015_double_quotes_in_string_literal_are_kept():
    mt = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")
    dialect = _dialect(dialect_core)
    assert field(dialect.capabilities, "constraint_names") is False

    manifest, catalog = _build(mt)
    modes = {
        "entity.shop.dim_date": {
            "ck_dim_date_quarter": "native",
            "ck_dim_date_label": "native",
        }
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    constraint_changes = [
        c for c in changes if field(c, "kind") in ("add_constraint", "drop_constraint")
    ]

    adds = [c for c in constraint_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in constraint_changes if field(c, "kind") == "drop_constraint"]

    # The quarter check gives no change.
    for c in drops:
        assert field(c, "detail").get("name") != "dim_date_quarter_check", c
    for c in adds:
        assert field(c, "detail").get("expression") != QUARTER_EXPR, c
        assert field(c, "constraint") != "ck_dim_date_quarter", c

    # The label check gives add_constraint for the desired check ...
    assert len(adds) == 1, constraint_changes
    add = adds[0]
    assert field(add, "unique_id") == "entity.shop.dim_date"
    assert field(add, "classification") == "additive"
    add_detail = field(add, "detail")
    assert add_detail.get("expression") == LABEL_EXPR
    assert add_detail.get("mode") == "native"
    assert field(add, "constraint_kind") in (None, "check")

    # ... and drop_constraint "dim_date_label_check".
    assert len(drops) == 1, constraint_changes
    drop = drops[0]
    assert field(drop, "classification") == "safe"
    drop_detail = field(drop, "detail")
    assert drop_detail.get("name") == "dim_date_label_check"
    assert drop_detail.get("expression") == CAT_LABEL_EXPR

    assert len(constraint_changes) == 2, constraint_changes