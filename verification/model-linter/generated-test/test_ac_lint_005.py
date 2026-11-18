# hotdocs-criterion: sha256:a5c4db24415ff7ab7ebdd09aeef21944d2448e1d125b8bfd2c3a0b51ea4d13d3
import importlib.util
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


def _load_manifest_types():
    gen = next(
        p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _build_manifest(mt):
    wide_columns = [
        mt.Column(name="id", type="bigint", nullable=False, description=""),
        mt.Column(name="a", type="bigint", description=""),
        mt.Column(name="b", type="bigint", description=""),
        mt.Column(name="c", type="bigint", description=""),
    ]
    wide = mt.Node(
        unique_id="entity.shop.wide",
        resource_type="entity",
        package="shop",
        name="wide",
        schema="core",
        description="A wide entity used for lint testing",
        columns=wide_columns,
        primary_key=mt.KeyConstraint(name="pk_wide", columns=["id"], enforcement="auto"),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_wide_ref",
                columns=["a", "b"],
                ref_unique_id="source.shop.raw.ref",
                referenced_columns=["a", "b"],
            )
        ],
        indexes=[mt.Index(name="ix_wide_abc", columns=["a", "b", "c"], unique=False)],
        original_file_path="models/wide.yml",
    )
    ref = mt.Node(
        unique_id="source.shop.raw.ref",
        resource_type="source",
        package="shop",
        name="ref",
        schema="raw",
        source_name="raw",
        description="Referenced source table",
        columns=[
            mt.Column(name="a", type="bigint", nullable=False, description="a"),
            mt.Column(name="b", type="bigint", nullable=False, description="b"),
        ],
        unique_keys=[mt.KeyConstraint(name="uq_ref_ab", columns=["a", "b"])],
        original_file_path="models/sources.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={wide.unique_id: wide, ref.unique_id: ref},
    )


def test_ac_lint_005_max_columns_column_descriptions_and_fk_index_prefix():
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)
    config = {
        "rules": {
            "max-columns": {"max": 3},
            "require-description": {"columns": True},
        }
    }

    findings = model_linter.lint(manifest, config)
    findings = list(findings)

    wide_findings = [f for f in findings if field(f, "node") == "entity.shop.wide"]

    max_col = [f for f in wide_findings if field(f, "rule") == "max-columns"]
    assert len(max_col) == 1, findings
    assert field(max_col[0], "column") is None

    req_desc = [f for f in wide_findings if field(f, "rule") == "require-description"]
    described_cols = [field(f, "column") for f in req_desc]
    assert sorted(c for c in described_cols if c is not None) == ["a", "b", "c", "id"], findings
    assert len(req_desc) == 4, findings
    assert all(c is not None for c in described_cols), findings

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings