# hotdocs-criterion: sha256:ef37e087750d52b7b20f03ae7fafe89878209a000dbb218cdb7cb750f3781352
"""AC-DIFF-023: a difference in identity produces a warning and no change,
not even an alter_column_default for that column (R-DIFF-005)."""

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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _build(mt, dc):
    desired_column = mt.Column(
        name="id",
        type="integer",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    catalog_column = mt.Column(
        name="id",
        type="integer",
        nullable=False,
        default="nextval('s')",
        identity=True,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={"physical_type": "INTEGER"},
        renamed_from=None,
    )
    entity = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[desired_column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    table = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[catalog_column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": entity},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": table},
    )
    dialect = dc.BaseDialect(quoting=False)
    resolved = dc.resolve_enforcement(entity, dialect.capabilities)
    modes = {"entity.shop.orders": dict(field(resolved, "modes"))}
    return manifest, catalog, dialect, modes


def test_ac_diff_023_identity_difference_warns_and_makes_no_change():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    manifest, catalog, dialect, modes = _build(mt, dc)

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    assert changes == [], "expected no change, got: " + repr(changes)
    for change in changes:
        assert field(change, "kind") != "alter_column_default"

    expected = "cannot change identity of core.orders.id"
    assert any(expected in str(w) for w in warnings), (
        "expected a warning holding " + repr(expected) + ", got: " + repr(warnings)
    )