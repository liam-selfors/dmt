# hotdocs-criterion: sha256:59cec7290f6eec8cad6e3302ac6e9c80edfcf5130cc2914a8341ea504443d915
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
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


def _doc(loader, project_dir, columns):
    # columns: list of (name, type)
    lines = ["version: 1", "entities:", "  - name: orders", "    columns:"]
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    col_data = []
    for i, (name, typ) in enumerate(columns):
        name_line = len(lines) + 1
        lines.append("      - name: " + name)
        lines.append("        type: " + repr(typ))
        positions["/entities/0/columns/" + str(i)] = name_line
        positions["/entities/0/columns/" + str(i) + "/name"] = name_line
        positions["/entities/0/columns/" + str(i) + "/type"] = name_line + 1
        col_data.append({"name": name, "type": typ})
    models = Path(project_dir) / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "orders.yml"
    file_path.write_text("\n".join(lines) + "\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [{"name": "orders", "columns": col_data}]}
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def test_column_types_parsed_and_formatted_valid(tmp_path):
    loader = _dep("model-file-loader")
    project_config = _dep("project-config")
    project = _project(project_config, tmp_path)
    target = _target(project_config)
    doc = _doc(loader, tmp_path, [("a", "VARCHAR(20)"), ("b", "number(10,2)")])

    result = model_compiler.compile_documents([doc], project, target)

    diags = list(field(result, "diagnostics"))
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert result.ok is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    cols = field(node, "columns")
    by_name = {field(c, "name"): field(c, "type") for c in cols}
    assert by_name["a"] == "string(20)"
    assert by_name["b"] == "decimal(10,2)"


def test_unparseable_type_gives_e205_at_type_line(tmp_path):
    loader = _dep("model-file-loader")
    project_config = _dep("project-config")
    project = _project(project_config, tmp_path)
    target = _target(project_config)
    doc = _doc(
        loader,
        tmp_path,
        [("a", "VARCHAR(20)"), ("b", "number(10,2)"), ("c", "integr")],
    )
    expected_line = doc.positions["/entities/0/columns/2/type"]
    assert expected_line == 10

    result = model_compiler.compile_documents([doc], project, target)

    assert result.ok is False
    assert field(result, "manifest") is None
    diags = list(field(result, "diagnostics"))
    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == expected_line
    assert field(d, "path") == "models/orders.yml"
    assert "integr" in field(d, "message")
    # The first two columns parse fine: no E205 at their type lines.
    other_lines = {
        doc.positions["/entities/0/columns/0/type"],
        doc.positions["/entities/0/columns/1/type"],
    }
    assert not any(field(x, "line") in other_lines for x in e205)