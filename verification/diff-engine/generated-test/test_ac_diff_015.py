# hotdocs-criterion: sha256:a74fce6642accb4eefbcf4fa0c5fd7b6a23f9631d8429de21c028ffa9f1700e6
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(path, module_name)


def _build_inputs():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    dialect = dc.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, constraint_names=False)

    entity_id = "entity.warehouse.dim_date"
    desired_node = mt.Node(
        unique_id=entity_id,
        resource_type="entity",
        package="warehouse",
        name="dim_date",
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=True),
            mt.Column(name="label", type="string", nullable=True),
        ],
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression="quarter IN (1, 2, 3, 4)", enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression="label <> 'say \"hi\"'", enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="warehouse",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={entity_id: desired_node},
    )

    catalog_node = mt.Node(
        unique_id="table.core.dim_date",
        resource_type="table",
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
        nodes={"table.core.dim_date": catalog_node},
    )

    modes = {entity_id: {"ck_dim_date_quarter": "native", "ck_dim_date_label": "native"}}
    return manifest, catalog, dialect, modes


def test_ac_diff_015_double_quotes_inside_string_literal_are_kept():
    manifest, catalog, dialect, modes = _build_inputs()

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]

    # The quarter check is equivalent: no add for it, no drop of its catalog check.
    assert not [c for c in adds if field(c, "constraint") == "ck_dim_date_quarter"], changes
    assert not [
        c for c in drops
        if (field(c, "detail") or {}).get("name") == "dim_date_quarter_check"
        or field(c, "constraint") == "dim_date_quarter_check"
    ], changes

    # The label check is not equivalent: add the desired check, drop the catalog one.
    label_adds = [c for c in adds if field(c, "constraint") == "ck_dim_date_label"]
    assert len(label_adds) == 1, changes
    assert field(label_adds[0], "classification") == "additive"
    assert (field(label_adds[0], "detail") or {}).get("mode") == "native"

    label_drops = [c for c in drops if (field(c, "detail") or {}).get("name") == "dim_date_label_check"]
    assert len(label_drops) == 1, changes
    assert field(label_drops[0], "classification") == "safe"

    # No other constraint changes.
    assert len(adds) == 1, changes
    assert len(drops) == 1, changes