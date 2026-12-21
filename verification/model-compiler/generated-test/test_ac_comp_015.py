# hotdocs-criterion: sha256:c5821fd9e6c9af2fb528c5a6419b4be9b4613f1153782075fc75e86736615126
"""AC-COMP-015: check expressions must parse (E216) and name only entity columns (E211)."""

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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _compile(tmp_path, expression):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "shop"
    models_dir = project_dir / "models"
    os.makedirs(str(models_dir))

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    model_text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: amount\n"
        + "        type: decimal(18,2)\n"
        + "      - name: status\n"
        + "        type: string\n"
        + "    checks:\n"
        + "      - expression: \"" + expression + "\"\n"
    )
    (models_dir / "orders.yml").write_text(model_text, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _diagnostics(result):
    return list(field(result, "diagnostics"))


def _codes(result):
    return [field(d, "code") for d in _diagnostics(result)]


def _errors(result):
    return [d for d in _diagnostics(result) if field(d, "severity") == "error"]


def test_valid_check_expression_is_accepted(tmp_path):
    result = _compile(tmp_path, "amount >= 0 and status in ('a', 'b')")

    codes = _codes(result)
    assert "E211" not in codes, [str(d) for d in _diagnostics(result)]
    assert "E216" not in codes, [str(d) for d in _diagnostics(result)]
    assert _errors(result) == [], [str(d) for d in _diagnostics(result)]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes
    checks = field(nodes["entity.shop.orders"], "checks")
    assert len(checks) == 1


def test_unknown_column_in_check_gives_e211_naming_it(tmp_path):
    result = _compile(tmp_path, "amout > 0")

    e211 = [d for d in _diagnostics(result) if field(d, "code") == "E211"]
    assert e211, [str(d) for d in _diagnostics(result)]
    assert all(field(d, "severity") == "error" for d in e211)
    assert any("amout" in field(d, "message") for d in e211), [
        field(d, "message") for d in e211
    ]
    assert "E216" not in _codes(result)
    assert field(result, "manifest") is None


def test_unparseable_check_gives_e216(tmp_path):
    result = _compile(tmp_path, "amount >>> 1 (((")

    e216 = [d for d in _diagnostics(result) if field(d, "code") == "E216"]
    assert e216, [str(d) for d in _diagnostics(result)]
    assert all(field(d, "severity") == "error" for d in e216)
    assert field(result, "manifest") is None