# hotdocs-criterion: sha256:543b7b1d75a058f34e588f895bc3ac4751c46c8c6d246114fcb87d49655056d3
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


def _project(tmp_path):
    pc = _dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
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


def _target():
    pc = _dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(tmp_path, expression):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    path = models / "orders.yml"
    path.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "schema": "main",
                "columns": [
                    {"name": "amount", "type": "integer"},
                    {"name": "status", "type": "string"},
                ],
                "checks": [{"expression": expression}],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/schema": 4,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 6,
        "/entities/0/columns/0/name": 6,
        "/entities/0/columns/0/type": 7,
        "/entities/0/columns/1": 8,
        "/entities/0/columns/1/name": 8,
        "/entities/0/columns/1/type": 9,
        "/entities/0/checks": 10,
        "/entities/0/checks/0": 11,
        "/entities/0/checks/0/expression": 11,
    }
    return mfl.RawDocument(ref=ref, data=data, positions=positions)


def _compile(tmp_path, expression):
    doc = _doc(tmp_path, expression)
    return model_compiler.compile_documents([doc], _project(tmp_path), _target())


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_valid_check_is_accepted(tmp_path):
    expr = "amount >= 0 and status in ('a', 'b')"
    result = _compile(tmp_path, expr)
    codes = _codes(result)
    assert "E211" not in codes, [str(d) for d in field(result, "diagnostics")]
    assert "E216" not in codes, [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    checks = field(node, "checks")
    assert any(field(c, "expression") == expr for c in checks)


def test_unknown_column_gives_e211_naming_column(tmp_path):
    result = _compile(tmp_path, "amout > 0")
    diags = field(result, "diagnostics")
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert e211, [str(d) for d in diags]
    assert any("amout" in field(d, "message") for d in e211), [str(d) for d in e211]
    assert all(field(d, "severity") == "error" for d in e211)
    assert "E216" not in _codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_unparseable_check_gives_e216(tmp_path):
    result = _compile(tmp_path, "amount >>> 1 (((")
    diags = field(result, "diagnostics")
    e216 = [d for d in diags if field(d, "code") == "E216"]
    assert e216, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in e216)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None