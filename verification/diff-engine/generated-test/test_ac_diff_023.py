# hotdocs-criterion: sha256:830db2ea9be8ece789fe80d2a2f546bac7607ac2f7d4684828fc307b64c9bca9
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
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build(mt):
    desired_col = mt.Column(
        name="id",
        type="integer",
        nullable=False,
        default=None,
        identity=False,
        description="",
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
        columns=[desired_col],
        primary_key=None,
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": entity},
    )

    catalog_col = mt.Column(
        name="id",
        type="integer",
        nullable=False,
        default="nextval('s')",
        identity=True,
        description="",
        meta={"physical_type": "INTEGER"},
    )
    catalog_col.default_printed = "nextval('s')"
    table = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[catalog_col],
        primary_key=None,
        renamed_from=None,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": table},
    )
    return manifest, catalog


def test_ac_diff_023_identity_difference_warns_and_makes_no_change():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest, catalog = _build(mt)
    dialect = dc.BaseDialect()
    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    assert changes == [], "expected no change, got: " + repr(changes)

    warnings = [str(w) for w in field(result, "warnings")]
    expected = "cannot change identity of core.orders.id"
    assert any(expected in w for w in warnings), (
        "expected warning " + repr(expected) + " in " + repr(warnings)
    )