# hotdocs-criterion: sha256:68a636de289fb0d451ec3cd237c7eebbeefc3adb48ad3df498b4e5378e6ea0a7
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve() / "_")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _load_dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise AssertionError("could not locate dependency " + repr(slug))


QUARTER_EXPR = "quarter IN (1, 2, 3, 4)"
LABEL_EXPR = "label <> 'say \"hi\"'"
CAT_QUARTER_EXPR = "(\"quarter\" IN (1, 2, 3, 4))"
CAT_LABEL_EXPR = "(label <> 'say hi')"


def _make_dialect(dialect_core):
    class NoConstraintNamesDialect(dialect_core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.capabilities = dataclasses.replace(self.capabilities, constraint_names=False)

    return NoConstraintNamesDialect()


def _columns(mt):
    return [
        mt.Column(name="quarter", type="integer"),
        mt.Column(name="label", type="string"),
    ]


def _build(mt):
    entity = mt.Node(
        unique_id="entity.shop.dim_date",
        resource_type="entity",
        package="shop",
        name="dim_date",
        database=None,
        schema="core",
        columns=_columns(mt),
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression=QUARTER_EXPR, enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression=LABEL_EXPR, enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.dim_date": entity},
    )
    table = mt.Node(
        unique_id="table.core.dim_date",
        resource_type="table",
        package=None,
        name="dim_date",
        database=None,
        schema="core",
        columns=_columns(mt),
        checks=[
            mt.Check(name="dim_date_quarter_check", expression=CAT_QUARTER_EXPR),
            mt.Check(name="dim_date_label_check", expression=CAT_LABEL_EXPR),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.dim_date": table},
    )
    modes = {"entity.shop.dim_date": {"ck_dim_date_quarter": "native", "ck_dim_date_label": "native"}}
    return manifest, catalog, modes


def test_ac_diff_015_double_quotes_inside_string_literal_are_kept():
    mt = _load_dependency("manifest-types", "Manifest")
    dialect_core = _load_dependency("dialect-core", "BaseDialect")

    manifest, catalog, modes = _build(mt)
    dialect = _make_dialect(dialect_core)
    assert dialect.capabilities.constraint_names is False

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]

    add_exprs = [field(c, "detail").get("expression") for c in adds]
    drop_names = [field(c, "detail").get("name") for c in drops]

    # The quarter check is equivalent: no change.
    assert QUARTER_EXPR not in add_exprs, changes
    assert "dim_date_quarter_check" not in drop_names, changes

    # The label check differs: add the desired, drop the catalog one.
    label_adds = [c for c in adds if field(c, "detail").get("expression") == LABEL_EXPR]
    assert len(label_adds) == 1, changes
    assert field(label_adds[0], "detail").get("mode") == "native"

    label_drops = [c for c in drops if field(c, "detail").get("name") == "dim_date_label_check"]
    assert len(label_drops) == 1, changes
    assert field(label_drops[0], "detail").get("expression") == CAT_LABEL_EXPR

    # Only those two constraint changes.
    assert len(adds) == 1, changes
    assert len(drops) == 1, changes