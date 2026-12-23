# hotdocs-criterion: sha256:014ab8dd41f68f18a338cc4028e467c39c0ff071444ff0791d8c179bd4b02ccf
import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _catalog(extra_checks=None):
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False, default=None, identity=True,
                  description="", classification=None, tags=[], accepted_values=None,
                  meta={}, renamed_from=None),
        mt.Column(name="email", type="string(320)", nullable=False, default=None, identity=False,
                  description="", classification=None, tags=[], accepted_values=None,
                  meta={}, renamed_from=None),
        mt.Column(name="note", type="string", nullable=True, default="'x'", identity=False,
                  description="n", classification=None, tags=[], accepted_values=None,
                  meta={}, renamed_from=None),
    ]
    checks = []
    for name, expression in (extra_checks or []):
        checks.append(mt.Check(name=name, expression=expression, enforcement="auto"))
    node = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=checks,
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.customer": node},
    )


def test_ac_rev_001_table_becomes_model_file():
    yaml = pytest.importorskip("yaml")
    files = reverse_engineer.to_model_files(_catalog())
    assert "core/customer.yml" in files
    text = files["core/customer.yml"]
    loaded = yaml.safe_load(text)
    expected = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "schema": "core",
                "description": "Customers",
                "columns": [
                    {"name": "id", "type": "bigint", "identity": True},
                    {"name": "email", "type": "string(320)", "nullable": False},
                    {"name": "note", "type": "string", "default": "'x'", "description": "n"},
                ],
                "primary_key": {"columns": ["id"], "name": "pk_customer"},
            }
        ],
    }
    assert loaded == expected


def test_ac_rev_001_long_check_expression_on_one_line():
    prefix = "note is null or note between 1 and "
    expression = prefix + "9" * (150 - len(prefix))
    assert len(expression) == 150
    files = reverse_engineer.to_model_files(_catalog([("ck_long", expression)]))
    assert "core/customer.yml" in files
    text = files["core/customer.yml"]
    assert any(expression in line for line in text.splitlines())