# hotdocs-criterion: sha256:6dd2d1b98809fbac6edf7420a228c85be4bdbf8751be6d2a14f6398d2538ebd7
import dataclasses
import importlib.util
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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _constraint_name(change):
    c = field(change, "constraint")
    if c is None or isinstance(c, str):
        return c
    return field(c, "name")


def test_ac_diff_015_checks_matched_by_expression_keep_quotes_in_literals():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, constraint_names=False)
    assert dialect.capabilities.constraint_names is False

    quarter_name = "ck_dim_date_quarter"
    label_name = "ck_dim_date_label"
    uid = "entity.shop.dim_date"

    desired_node = mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name="dim_date",
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=True),
            mt.Column(name="label", type="string", nullable=True),
        ],
        checks=[
            mt.Check(name=quarter_name, expression="quarter IN (1, 2, 3, 4)", enforcement="native"),
            mt.Check(name=label_name, expression="label <> 'say \"hi\"'", enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={uid: desired_node},
    )

    catalog_uid = "table.core.dim_date"
    catalog_node = mt.Node(
        unique_id=catalog_uid,
        resource_type="table",
        package=None,
        name="dim_date",
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=True, meta={"physical_type": "INTEGER"}),
            mt.Column(name="label", type="string", nullable=True, meta={"physical_type": "VARCHAR"}),
        ],
        checks=[
            mt.Check(name="dim_date_quarter_check", expression="(\"quarter\" IN (1, 2, 3, 4))"),
            mt.Check(name="dim_date_label_check", expression="(label <> 'say hi')"),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={catalog_uid: catalog_node},
    )

    modes = {uid: {quarter_name: "native", label_name: "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]

    # Quarter check: no change at all.
    assert not any(_constraint_name(c) == quarter_name for c in adds), changes
    assert not any(
        field(field(c, "detail"), "name") == "dim_date_quarter_check"
        or _constraint_name(c) == "dim_date_quarter_check"
        for c in drops
    ), changes

    # Label check: add the desired check, drop the catalog one.
    label_adds = [c for c in adds if _constraint_name(c) == label_name]
    assert len(label_adds) == 1, changes
    assert field(field(label_adds[0], "detail"), "mode") == "native"
    assert field(label_adds[0], "classification") == "additive"

    label_drops = [c for c in drops if field(field(c, "detail"), "name") == "dim_date_label_check"]
    assert len(label_drops) == 1, changes
    assert field(label_drops[0], "classification") == "safe"

    assert len(adds) == 1, changes
    assert len(drops) == 1, changes