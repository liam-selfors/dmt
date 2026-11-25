# hotdocs-criterion: sha256:911dc37b2a50b47f664378651549f9a36540a95a189f0ea527b4636e03a752a4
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


def load_dep(slug):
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


def _project_and_target(tmp_path):
    project_config = load_dep("project-config")
    project = project_config.ProjectConfig(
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


def _doc(tmp_path, entity):
    loader = load_dep("model-file-loader")
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    file_path = models_dir / "things.yml"
    file_path.write_text("version: 1\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/things.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [entity]}
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
    }
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def _entity(with_bad_index):
    entity = {
        "name": "things",
        "columns": [
            {"name": "Id", "type": "integer"},
            {"name": "name", "type": "string"},
        ],
        "primary_key": ["id"],
        "unique_keys": [{"columns": ["NAME"]}],
    }
    if with_bad_index:
        entity["indexes"] = [{"columns": ["nme"]}]
    return entity


def test_key_columns_stored_with_declared_spelling(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_bad_index=False))
    result = model_compiler.compile_documents([doc], project, target)

    diags = field(result, "diagnostics")
    assert [field(d, "code") for d in diags if field(d, "code") == "E211"] == []
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.things"]
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]

    uks = field(node, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]


def test_index_on_missing_column_gives_e211_naming_column(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_bad_index=True))
    result = model_compiler.compile_documents([doc], project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diags = field(result, "diagnostics")
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert len(e211) >= 1
    assert all(field(d, "severity") == "error" for d in e211)
    assert any("nme" in field(d, "message") for d in e211)
    # Only the index's missing column triggers E211; Id/name match case-insensitively.
    for d in e211:
        assert "nme" in field(d, "message")