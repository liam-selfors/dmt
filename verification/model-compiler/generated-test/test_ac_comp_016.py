# hotdocs-criterion: sha256:fe526ade1e1391711392d6389ee0dce68e1b5f1729d731ed8514bb510daf71fa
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


def _project(tmp_path):
    pc = _dependency("project-config")
    project = pc.ProjectConfig(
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
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _doc(tmp_path, entity_name, columns, scalar_texts):
    mfl = _dependency("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    file_path = models / (entity_name + ".yml")
    file_path.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/" + entity_name + ".yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [{"name": entity_name, "columns": columns}]}
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 4,
    }
    line = 5
    for i, col in enumerate(columns):
        base = "/entities/0/columns/" + str(i)
        positions[base] = line
        for key in col:
            positions[base + "/" + key] = line
            line += 1
    return mfl.RawDocument(
        ref=ref, data=data, positions=positions, scalar_texts=dict(scalar_texts)
    )


def _accepted_columns():
    return [
        {"name": "id", "type": "bigint", "primary_key": True},
        {"name": "qty", "type": "integer", "default": 0},
        {"name": "delta", "type": "decimal(10,2)", "default": -1.5},
        {"name": "label", "type": "string", "default": "'it''s'"},
        {"name": "created_at", "type": "timestamp", "default": "CURRENT_TIMESTAMP"},
        {"name": "active", "type": "boolean", "default": "true"},
    ]


def _accepted_texts():
    return {
        "/entities/0/columns/1/default": "0",
        "/entities/0/columns/2/default": "-1.5",
    }


def _diags(result):
    return list(field(result, "diagnostics"))


def _errors(result, code):
    return [
        d for d in _diags(result)
        if field(d, "code") == code and field(d, "severity") == "error"
    ]


def test_first_five_defaults_are_accepted(tmp_path):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, "orders", _accepted_columns(), _accepted_texts())
    result = model_compiler.compile_documents([doc], project, target, repo_root=None)
    diags = _diags(result)
    assert not [d for d in diags if field(d, "code") in ("E215", "E213")], [
        str(d) for d in diags
    ]
    assert field(result, "ok") is True, [str(d) for d in diags]
    assert field(result, "manifest") is not None


def test_now_function_default_gives_e215(tmp_path):
    project, target = _project(tmp_path)
    columns = [
        {"name": "id", "type": "bigint", "primary_key": True},
        {"name": "seen_at", "type": "timestamp", "default": "now()"},
    ]
    doc = _doc(tmp_path, "events", columns, {})
    result = model_compiler.compile_documents([doc], project, target, repo_root=None)
    e215 = _errors(result, "E215")
    assert len(e215) == 1, [str(d) for d in _diags(result)]
    assert "now()" in field(e215[0], "message")
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_identity_on_string_column_gives_e213(tmp_path):
    project, target = _project(tmp_path)
    columns = [
        {"name": "id", "type": "bigint", "primary_key": True},
        {"name": "code", "type": "string", "identity": True},
    ]
    doc = _doc(tmp_path, "codes", columns, {})
    result = model_compiler.compile_documents([doc], project, target, repo_root=None)
    e213 = _errors(result, "E213")
    assert len(e213) >= 1, [str(d) for d in _diags(result)]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_all_together(tmp_path):
    project, target = _project(tmp_path)
    columns = _accepted_columns() + [
        {"name": "seen_at", "type": "timestamp", "default": "now()"},
        {"name": "code", "type": "string", "identity": True},
    ]
    doc = _doc(tmp_path, "mixed", columns, _accepted_texts())
    result = model_compiler.compile_documents([doc], project, target, repo_root=None)
    e215 = _errors(result, "E215")
    assert len(e215) == 1, [str(d) for d in _diags(result)]
    assert "now()" in field(e215[0], "message")
    for accepted in ("'it''s'", "CURRENT_TIMESTAMP", "-1.5"):
        assert accepted not in field(e215[0], "message")
    assert len(_errors(result, "E213")) >= 1, [str(d) for d in _diags(result)]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None