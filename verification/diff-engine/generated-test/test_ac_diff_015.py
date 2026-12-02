# hotdocs-criterion: sha256:acd3035a8950b9340858e375801ddb4c540765f7c376f51bd139d0d10d0000a8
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_dialect(dc):
    dialect = dc.BaseDialect()
    caps = dataclasses.replace(dialect.capabilities, constraint_names=False)
    try:
        dialect.capabilities = caps
    except AttributeError:
        class _NoNamesDialect(dc.BaseDialect):
            capabilities = caps
        dialect = _NoNamesDialect()
    assert field(dialect.capabilities, "constraint_names") is False
    return dialect


QUARTER_DESIRED = "quarter IN (1, 2, 3, 4)"
LABEL_DESIRED = "label <> 'say \"hi\"'"
QUARTER_CATALOG = "(\"quarter\" IN (1, 2, 3, 4))"
LABEL_CATALOG = "(label <> 'say hi')"


def _columns(mt, with_physical):
    cols = []
    for name, typ, phys in (("quarter", "integer", "INTEGER"), ("label", "string", "VARCHAR")):
        meta = {"physical_type": phys} if with_physical else {}
        cols.append(mt.Column(name=name, type=typ, nullable=True, meta=meta))
    return cols


def _build(mt):
    entity = mt.Node(
        unique_id="entity.shop.dim_date",
        resource_type="entity",
        package="shop",
        name="dim_date",
        schema="core",
        columns=_columns(mt, False),
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression=QUARTER_DESIRED, enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression=LABEL_DESIRED, enforcement="native"),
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
        schema="core",
        columns=_columns(mt, True),
        checks=[
            mt.Check(name="dim_date_quarter_check", expression=QUARTER_CATALOG, enforcement="native"),
            mt.Check(name="dim_date_label_check", expression=LABEL_CATALOG, enforcement="native"),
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
    return manifest, catalog


def test_ac_diff_015_double_quotes_inside_string_literal_are_kept():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    dialect = _make_dialect(dc)
    manifest, catalog = _build(mt)
    modes = {
        "entity.shop.dim_date": {
            "ck_dim_date_quarter": "native",
            "ck_dim_date_label": "native",
        }
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]

    # Quarter check: equivalent expressions -> no change at all.
    for c in adds:
        detail = field(c, "detail") or {}
        assert detail.get("expression") != QUARTER_DESIRED, changes
        assert field(c, "constraint") != "ck_dim_date_quarter", changes
    for c in drops:
        detail = field(c, "detail") or {}
        assert detail.get("name") != "dim_date_quarter_check", changes

    # Label check: not equivalent -> add desired, drop catalog one.
    label_adds = [
        c for c in adds
        if (field(c, "detail") or {}).get("expression") == LABEL_DESIRED
    ]
    assert len(label_adds) == 1, changes
    assert len(adds) == 1, changes
    add = label_adds[0]
    assert field(add, "unique_id") == "entity.shop.dim_date"
    assert field(add, "classification") == "additive"
    assert field(add, "detail").get("mode") == "native"

    label_drops = [
        c for c in drops
        if (field(c, "detail") or {}).get("name") == "dim_date_label_check"
    ]
    assert len(label_drops) == 1, changes
    assert len(drops) == 1, changes
    drop = label_drops[0]
    assert field(drop, "classification") == "safe"
    assert field(drop, "detail").get("expression") == LABEL_CATALOG