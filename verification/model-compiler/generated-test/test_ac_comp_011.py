# hotdocs-criterion: sha256:36ae64a29f4431737e80ab50843be280a2d3f19a9eddd8e5b7ef34437ac151f6
"""AC-COMP-011: foreign key referenced_columns defaulting and validation (R-COMP-011)."""
import importlib.util
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep(slug):
    """Load a dependency of the component the way the component does, sharing one copy."""
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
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


def _positions(data):
    positions = {}

    def esc(key):
        return str(key).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
    project_config = _dep("project-config")
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _customer():
    return {
        "name": "customer",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "email", "type": "string", "nullable": False},
            {"name": "name", "type": "string", "nullable": False},
        ],
        "primary_key": ["id"],
        "unique_keys": [{"name": "uq_customer_email", "columns": ["email"]}],
    }


FK_UNSET = {
    "name": "fk_unset",
    "columns": ["customer_id"],
    "references": "ref('customer')",
}
FK_EMAIL = {
    "name": "fk_email",
    "columns": ["customer_email"],
    "references": "ref('customer')",
    "referenced_columns": ["email"],
}
FK_NAME = {
    "name": "fk_name",
    "columns": ["customer_name"],
    "references": "ref('customer')",
    "referenced_columns": ["name"],
}
FK_COUNT = {
    "name": "fk_count",
    "columns": ["a", "b"],
    "references": "ref('customer')",
    "referenced_columns": ["id"],
}


def _orders(foreign_keys):
    return {
        "name": "orders",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "customer_id", "type": "bigint", "nullable": False},
            {"name": "customer_email", "type": "string", "nullable": False},
            {"name": "customer_name", "type": "string", "nullable": False},
            {"name": "a", "type": "bigint", "nullable": False},
            {"name": "b", "type": "bigint", "nullable": False},
        ],
        "primary_key": ["id"],
        "foreign_keys": [dict(fk) for fk in foreign_keys],
    }


def _compile(tmp_path, foreign_keys):
    loader = _dep("model-file-loader")
    project, target = _project(tmp_path)
    models_dir = tmp_path / "models"
    models_dir.mkdir(exist_ok=True)
    data = {"version": 1, "entities": [_customer(), _orders(foreign_keys)]}
    ref = loader.ModelFileRef(
        package="shop",
        path=str(models_dir / "shop.yml"),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.RawDocument(ref=ref, data=data, positions=_positions(data))
    return model_compiler.compile_documents([doc], project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def _fk(result, name):
    manifest = field(result, "manifest")
    assert manifest is not None
    node = field(manifest, "nodes")["entity.shop.orders"]
    for fk in field(node, "foreign_keys"):
        if field(fk, "name") == name:
            return fk
    raise AssertionError("foreign key " + repr(name) + " not in manifest")


def test_unset_defaults_to_primary_key_and_unique_key_accepted(tmp_path):
    result = _compile(tmp_path, [FK_UNSET, FK_EMAIL])
    assert _error_codes(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert "E208" not in _codes(result)
    assert "E209" not in _codes(result)
    assert result.ok

    first = _fk(result, "fk_unset")
    assert [c.lower() for c in field(first, "referenced_columns")] == ["id"]
    assert field(first, "ref_unique_id") == "entity.shop.customer"

    second = _fk(result, "fk_email")
    assert [c.lower() for c in field(second, "referenced_columns")] == ["email"]
    assert field(second, "ref_unique_id") == "entity.shop.customer"


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    result = _compile(tmp_path, [FK_NAME])
    assert "E208" in _error_codes(result)
    assert "E209" not in _codes(result)
    assert not result.ok
    assert field(result, "manifest") is None


def test_count_mismatch_gives_e209(tmp_path):
    result = _compile(tmp_path, [FK_COUNT])
    assert "E209" in _error_codes(result)
    assert not result.ok
    assert field(result, "manifest") is None


def test_all_four_foreign_keys_together(tmp_path):
    result = _compile(tmp_path, [FK_UNSET, FK_EMAIL, FK_NAME, FK_COUNT])
    errors = _error_codes(result)
    assert "E208" in errors
    assert "E209" in errors
    assert not result.ok
    assert field(result, "manifest") is None