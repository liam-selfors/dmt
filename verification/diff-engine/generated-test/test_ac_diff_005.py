# hotdocs-criterion: sha256:be78ca06f1a22b175dad7cd9af3cafbcb9d5f28823315fd312711a74ec0c2a46
"""AC-DIFF-005: matched-column nullability, default, comment and identity diffs."""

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
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(mt, name, *, nullable, default, identity, description, meta=None):
    return mt.Column(
        name=name,
        type="string",
        nullable=nullable,
        default=default,
        identity=identity,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def _node(mt, *, unique_id, resource_type, package, description, columns,
          original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description=description,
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


def test_ac_diff_005_matched_column_changes_and_identity_warning():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    phys = {"physical_type": "VARCHAR"}
    catalog_node = _node(
        mt,
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        description="T",
        columns=[
            _column(mt, "x", nullable=True, default="'a'", identity=False,
                    description="", meta=phys),
            _column(mt, "y", nullable=True, default=None, identity=True,
                    description="", meta=phys),
        ],
        original_file_path=None,
    )
    desired_node = _node(
        mt,
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        description="T2",
        columns=[
            _column(mt, "x", nullable=False, default="'A'", identity=False,
                    description="X col"),
            _column(mt, "y", nullable=True, default=None, identity=False,
                    description=""),
        ],
        original_file_path="models/t.yml",
    )

    defaults = {"enforcement": "auto", "strict_constraints": False}
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults=dict(defaults),
        nodes={"entity.shop.t": desired_node},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults=dict(defaults),
        nodes={"table.core.t": catalog_node},
    )

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [
        c for c in changes
        if field(c, "kind") == "alter_column_nullable" and field(c, "column") == "x"
    ]
    assert len(nullable_changes) == 1, kinds
    assert field(field(nullable_changes[0], "detail"), "nullable") is False

    col_comments = [
        c for c in changes
        if field(c, "kind") == "alter_column_comment" and field(c, "column") == "x"
    ]
    assert len(col_comments) == 1, kinds

    table_comments = [c for c in changes if field(c, "kind") == "alter_table_comment"]
    assert len(table_comments) == 1, kinds

    assert "alter_column_default" not in kinds, kinds

    # identity difference produces no change for column y
    assert not [c for c in changes if field(c, "column") == "y"], kinds

    warnings = list(field(result, "warnings"))
    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings