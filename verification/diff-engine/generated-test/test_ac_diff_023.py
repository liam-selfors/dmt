# hotdocs-criterion: sha256:cee6d53585a06b8a91ea1ebdf4261cd4747fdf2672c0986e9f8c8d5aa7277cd5
"""AC-DIFF-023 (R-DIFF-005): an identity difference gives a warning and no change.

Given a column id integer that is not identity and has no default, and a
catalog column id that is identity with default "nextval('s')", when diff
is called, then there is no change, and warnings holds
"cannot change identity of core.orders.id".
"""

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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    seen = set()
    for start in starts:
        for parent in [start] + list(start.parents):
            candidates = []
            if parent.name == "gen":
                candidates.append(parent)
            candidates.append(parent / "gen")
            for gen in candidates:
                if gen in seen:
                    continue
                seen.add(gen)
                base = gen / slug
                flat = base / (module_name + ".py")
                if flat.is_file():
                    return flat, module_name
                pkg = base / module_name / "__init__.py"
                if pkg.is_file():
                    return pkg, module_name
    raise RuntimeError("cannot find dependency " + slug)


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_dialect(dc):
    class FakeDuckDBDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="duckdb"
            )

    return FakeDuckDBDialect()


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _node(mt, unique_id, resource_type, package, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def test_ac_diff_023_identity_difference_warns_and_makes_no_change():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    desired_col = mt.Column(
        name="id",
        type="integer",
        nullable=True,
        default=None,
        identity=False,
        description="",
    )
    catalog_col = mt.Column(
        name="id",
        type="integer",
        nullable=True,
        default="nextval('s')",
        identity=True,
        description="",
    )
    catalog_col.default_printed = "nextval('s')"

    entity = _node(
        mt, "entity.shop.orders", "entity", "shop", [desired_col], "models/orders.yml"
    )
    table = _node(mt, "table.core.orders", "table", None, [catalog_col], None)

    manifest = _manifest(mt, {"entity.shop.orders": entity}, "shop")
    catalog = _manifest(mt, {"table.core.orders": table}, None)
    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, _make_dialect(dc), modes)

    changes = list(field(result, "changes"))
    assert changes == [], "expected no change, got " + repr(changes)

    warnings = list(field(result, "warnings"))
    expected = "cannot change identity of core.orders.id"
    assert any(expected in str(w) for w in warnings), (
        "warnings " + repr(warnings) + " do not hold " + repr(expected)
    )