# hotdocs-criterion: sha256:41d3f6d32358e03c23bd2f559aeeda768bebf38c0875a950571870d14508165d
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
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dependency_path(slug)
    assert path is not None, "cannot locate dependency " + repr(slug)
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _make_dialect(dc):
    class NoNamesDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            base_caps = getattr(dc.BaseDialect, "capabilities", None)
            if base_caps is None or isinstance(base_caps, property):
                base_caps = dc.BaseDialect().capabilities
            self.capabilities = dataclasses.replace(
                base_caps,
                dialect="duckdb",
                constraint_names=False,
            )

    return NoNamesDialect()


DESIRED_QUARTER = "quarter IN (1, 2, 3, 4)"
DESIRED_LABEL = "label <> 'say \"hi\"'"
CATALOG_QUARTER = "(\"quarter\" IN (1, 2, 3, 4))"
CATALOG_LABEL = "(label <> 'say hi')"


def _columns(mt):
    return [
        mt.Column(name="quarter", type="integer"),
        mt.Column(name="label", type="string"),
    ]


def _manifest(mt):
    entity = mt.Node(
        unique_id="entity.shop.dim_date",
        resource_type="entity",
        package="shop",
        name="dim_date",
        schema="core",
        columns=_columns(mt),
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression=DESIRED_QUARTER, enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression=DESIRED_LABEL, enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.dim_date": entity},
    )


def _catalog(mt):
    table = mt.Node(
        unique_id="table.core.dim_date",
        resource_type="table",
        package=None,
        name="dim_date",
        schema="core",
        columns=_columns(mt),
        checks=[
            mt.Check(name="dim_date_quarter_check", expression=CATALOG_QUARTER),
            mt.Check(name="dim_date_label_check", expression=CATALOG_LABEL),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.dim_date": table},
    )


def test_ac_diff_015_double_quotes_inside_string_literal_are_kept():
    mt, dc = _deps()
    dialect = _make_dialect(dc)
    assert dialect.capabilities.constraint_names is False
    assert dialect.capabilities.dialect == dialect.name
    modes = {
        "entity.shop.dim_date": {
            "ck_dim_date_quarter": "native",
            "ck_dim_date_label": "native",
        }
    }

    result = diff_engine.diff(_manifest(mt), _catalog(mt), dialect, modes)
    changes = list(field(result, "changes"))

    mine = [c for c in changes if field(c, "relation_key") == "core.dim_date"]

    # The quarter check (equivalent expression) gives no change.
    for c in mine:
        assert field(c, "constraint") not in ("ck_dim_date_quarter", "dim_date_quarter_check"), c

    kinds = [field(c, "kind") for c in mine]
    assert kinds == ["drop_constraint", "add_constraint"], mine

    drop, add = mine

    assert field(drop, "constraint") == "dim_date_label_check"
    assert field(drop, "constraint_kind") == "check"
    assert field(drop, "unique_id") == "entity.shop.dim_date"
    drop_detail = field(drop, "detail")
    assert drop_detail["name"] == "dim_date_label_check"
    assert drop_detail["expression"] == CATALOG_LABEL

    assert field(add, "constraint") == "ck_dim_date_label"
    assert field(add, "constraint_kind") == "check"
    assert field(add, "unique_id") == "entity.shop.dim_date"
    add_detail = field(add, "detail")
    assert add_detail["mode"] == "native"
    assert add_detail["expression"] == DESIRED_LABEL