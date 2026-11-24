# hotdocs-criterion: sha256:932ef9ab601338f1ea059804922c804f4ab0a5cb495fe0f40faf0ae1a94a9bad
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
    id_col = mt.Column(
        name="id",
        type="bigint",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    email_col = mt.Column(
        name="email",
        type="string",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    node = mt.Node(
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
        columns=[id_col, email_col],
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
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": node},
    )


def test_ac_lint_001_default_rules_findings():
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)

    findings = model_linter.lint(manifest, None)

    got = sorted(
        (
            field(f, "rule"),
            field(f, "severity"),
            field(f, "node"),
            field(f, "column") if field(f, "column") is not None else "",
        )
        for f in findings
    )
    expected = sorted(
        [
            ("require-primary-key", "error", "entity.shop.orders", ""),
            ("require-description", "warn", "entity.shop.orders", ""),
            ("pii-classification", "warn", "entity.shop.orders", "email"),
        ]
    )
    assert got == expected

    by_rule = {field(f, "rule"): f for f in findings}
    assert field(by_rule["require-primary-key"], "column") is None
    assert field(by_rule["require-description"], "column") is None
    assert field(by_rule["pii-classification"], "column") == "email"
    assert "require-owner" not in by_rule
    assert all(field(f, "rule") != "require-owner" for f in findings)