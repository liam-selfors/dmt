# hotdocs-criterion: sha256:ee85ccb2156d9bacb48ec70f5a08bc6016900abc4f04ccbadf547f923960b22c
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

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
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
    for p in here.parents:
        roots.append(p / "gen")
    cwd = Path(os.getcwd()).resolve()
    roots.append(cwd / "gen")
    for p in cwd.parents:
        roots.append(p / "gen")
    for root in roots:
        base = root / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_dialect_class(dialect_core):
    class UpperFakeDialect(dialect_core.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                dialect_core.BaseDialect.capabilities, dialect="duckdb"
            )

        def render_type(self, type_text):
            return type_text.upper()

    return UpperFakeDialect


def _column(mt, name, type_text, meta=None):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def _node(mt, unique_id, resource_type, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package="shop" if resource_type == "entity" else None,
        name="t",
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


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_004_type_changes_classified():
    mt = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")
    UpperFakeDialect = _make_dialect_class(dialect_core)

    entity = _node(
        mt,
        "entity.shop.t",
        "entity",
        [
            _column(mt, "a", "string(40)"),
            _column(mt, "b", "decimal(8,2)"),
            _column(mt, "c", "integer"),
            _column(mt, "d", "integer"),
        ],
        "models/t.yml",
    )
    rel = mt.relation_key(entity)
    table = _node(
        mt,
        "table." + rel,
        "table",
        [
            _column(mt, "a", "string(20)", {"physical_type": "VARCHAR(20)"}),
            _column(mt, "b", "decimal(10,2)"),
            _column(mt, "c", "integer"),
            _column(mt, "d", "weird", {"physical_type": "WEIRD"}),
        ],
        None,
    )
    manifest = _manifest(mt, "shop", {"entity.shop.t": entity})
    catalog = _manifest(mt, None, {"table." + rel: table})
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, UpperFakeDialect(), modes)
    changes = field(result, "changes")

    def for_column(name):
        return [ch for ch in changes if field(ch, "column") == name]

    a = for_column("a")
    assert len(a) == 1, a
    assert field(a[0], "kind") == "alter_column_type"
    assert field(a[0], "classification") == "safe"
    assert field(field(a[0], "detail"), "change") == "widening"

    b = for_column("b")
    assert len(b) == 1, b
    assert field(b[0], "kind") == "alter_column_type"
    assert field(b[0], "classification") == "destructive"
    assert field(field(b[0], "detail"), "change") == "narrowing"

    c = for_column("c")
    assert c == [], c

    d = for_column("d")
    assert len(d) == 1, d
    assert field(d[0], "kind") == "alter_column_type"
    assert field(d[0], "classification") == "destructive"
    assert field(field(d[0], "detail"), "change") == "incompatible"