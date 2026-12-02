# hotdocs-criterion: sha256:48c96c404dec3c0746adf785ceb60c5f57171bb947b01201df3dafc1f370464c
import importlib.util
import os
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _project(project_dir):
    project_config = _dep("project-config")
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
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target():
    project_config = _dep("project-config")
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


COLUMNS = [
    ("code", "VARCHAR(20)"),
    ("amount", "number(10,2)"),
    ("qty", "integr"),
]


def _document(project_dir, columns):
    loader = _dep("model-file-loader")
    lines = ["version: 1", "entities:", "  - name: orders", "    columns:"]
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    data_columns = []
    type_lines = {}
    for i, (name, type_text) in enumerate(columns):
        name_line = len(lines) + 1
        lines.append("      - name: " + name)
        type_line = len(lines) + 1
        lines.append("        type: " + type_text)
        prefix = "/entities/0/columns/" + str(i)
        positions[prefix] = name_line
        positions[prefix + "/name"] = name_line
        positions[prefix + "/type"] = type_line
        type_lines[name] = type_line
        data_columns.append({"name": name, "type": type_text})

    models_dir = Path(project_dir) / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    file_path = models_dir / "orders.yml"
    file_path.write_text("\n".join(lines) + "\n")

    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [{"name": "orders", "columns": data_columns}],
    }
    doc = loader.RawDocument(ref=ref, data=data, positions=positions)
    return doc, type_lines


def _write_project_file(project_dir):
    Path(project_dir).mkdir(parents=True, exist_ok=True)
    (Path(project_dir) / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )


def test_valid_types_are_stored_canonically(tmp_path):
    project_dir = tmp_path / "proj"
    _write_project_file(project_dir)
    doc, _ = _document(project_dir, COLUMNS[:2])

    result = model_compiler.compile_documents([doc], _project(project_dir), _target())

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    types = {field(c, "name"): field(c, "type") for c in field(node, "columns")}
    assert types["code"] == "string(20)"
    assert types["amount"] == "decimal(10,2)"


def test_unparseable_type_gives_e205_at_type_line(tmp_path):
    project_dir = tmp_path / "proj"
    _write_project_file(project_dir)
    doc, type_lines = _document(project_dir, COLUMNS)

    result = model_compiler.compile_documents([doc], _project(project_dir), _target())

    diagnostics = field(result, "diagnostics")
    e205 = [d for d in diagnostics if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diagnostics]
    diag = e205[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "line") == type_lines["qty"]
    assert field(diag, "path") == "models/orders.yml"
    assert "integr" in field(diag, "message")

    # The valid types produce no type errors of their own.
    for d in e205:
        assert field(d, "line") != type_lines["code"]
        assert field(d, "line") != type_lines["amount"]

    assert field(result, "manifest") is None
    assert result.ok is False