# hotdocs-criterion: sha256:8dd2195ee27039b51cfc8487fb6cc81602baef148cbccca2f3dad6af73b3d378
"""AC-COMP-015: check expressions must parse as SQL and name only the entity's columns."""
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _project(project_config, project_dir):
    return project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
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
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
        postgres={"extensions": []},
    )


def _target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _compile_with_check(tmp_path, expression):
    project_config = _dependency("project-config")
    loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    yaml_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: amount\n"
        "        type: decimal(18,2)\n"
        "      - name: status\n"
        "        type: string\n"
        "    checks:\n"
        "      - expression: " + repr(expression) + "\n"
    )
    file_path = models_dir / "orders.yml"
    file_path.write_text(yaml_text, encoding="utf-8")

    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "amount", "type": "decimal(18,2)"},
                    {"name": "status", "type": "string"},
                ],
                "checks": [{"expression": expression}],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/1": 7,
        "/entities/0/columns/1/name": 7,
        "/entities/0/columns/1/type": 8,
        "/entities/0/checks": 10,
        "/entities/0/checks/0": 10,
        "/entities/0/checks/0/expression": 10,
    }
    doc = loader.RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})

    return model_compiler.compile_documents(
        [doc], _project(project_config, project_dir), _target(project_config)
    )


def _errors(result):
    return [
        d for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]


def test_valid_check_is_accepted(tmp_path):
    result = _compile_with_check(tmp_path, "amount >= 0 and status in ('a', 'b')")
    errors = _errors(result)
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_unknown_column_gives_e211_naming_it(tmp_path):
    result = _compile_with_check(tmp_path, "amout > 0")
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e211 = [d for d in _errors(result) if field(d, "code") == "E211"]
    assert e211, [str(d) for d in field(result, "diagnostics")]
    assert any("amout" in field(d, "message") for d in e211)


def test_unparsable_check_gives_e216(tmp_path):
    expression = "amount >>> 1 ((("
    result = _compile_with_check(tmp_path, expression)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e216 = [d for d in _errors(result) if field(d, "code") == "E216"]
    assert e216, [str(d) for d in field(result, "diagnostics")]
    message = field(e216[0], "message")
    assert "\n" not in message
    assert "\x1b" not in message
    assert message.startswith("check ck_orders_1 of ")
    assert "orders" in message
    assert message.endswith("is not valid SQL: " + expression)