# hotdocs-criterion: sha256:c86ddd5e1478d13623a5abf5cf16e7745711d22bc11f75d6b24a34bd64dbb5c0
import importlib.util
import os
import sys
from pathlib import Path

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_manifest():
    mt = _manifest_types()
    Column = mt.Column
    Node = mt.Node

    wide = Node(
        unique_id="entity.shop.wide",
        resource_type="entity",
        package="shop",
        name="wide",
        database=None,
        schema="core",
        source_name=None,
        description="A wide table for linting",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            Column(name="id", type="bigint", nullable=False),
            Column(name="a", type="bigint"),
            Column(name="b", type="bigint"),
            Column(name="c", type="bigint"),
        ],
        primary_key=mt.KeyConstraint(name="pk_wide", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_wide_parent",
                columns=["a", "b"],
                ref_unique_id="source.shop.src.parent",
                referenced_columns=["a", "b"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[],
        indexes=[mt.Index(name="ix_wide_abc", columns=["a", "b", "c"], unique=False)],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/wide.yml",
    )

    parent = Node(
        unique_id="source.shop.src.parent",
        resource_type="source",
        package="shop",
        name="parent",
        database=None,
        schema="raw",
        source_name="src",
        description="Parent source",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            Column(name="a", type="bigint", nullable=False),
            Column(name="b", type="bigint", nullable=False),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/sources.yml",
    )

    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={wide.unique_id: wide, parent.unique_id: parent},
    )


def test_ac_lint_005_max_columns_column_descriptions_fk_index_prefix():
    manifest = _build_manifest()
    config = {"rules": {"max-columns": {"max": 3}, "require-description": {"columns": True}}}

    findings = list(model_linter.lint(manifest, config))

    max_cols = [f for f in findings if field(f, "rule") == "max-columns"]
    assert len(max_cols) == 1, findings
    assert field(max_cols[0], "node") == "entity.shop.wide"
    assert field(max_cols[0], "column") is None

    desc = [f for f in findings if field(f, "rule") == "require-description"]
    col_desc = [f for f in desc if field(f, "column") is not None]
    entity_desc = [f for f in desc if field(f, "column") is None]
    assert entity_desc == [], findings
    assert len(col_desc) == 4, findings
    assert sorted(field(f, "column") for f in col_desc) == ["a", "b", "c", "id"]
    for f in col_desc:
        assert field(f, "node") == "entity.shop.wide"

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings