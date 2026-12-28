# hotdocs-criterion: sha256:718e6857dd1d324814603a45e677530e5852f8f145f0266f30953f37105e4756
"""AC-COMP-014: key/index columns must exist (case-insensitive), stored in declared spelling; else E211."""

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


def _dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _project_and_target(tmp_path):
    pc = _dep("project-config")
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
        postgres={"extensions": []},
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


def _doc(tmp_path, entity):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    fpath = models / "widget.yml"
    fpath.write_text("version: 1\n", encoding="utf-8")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(fpath),
        rel_path="models/widget.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [entity]}
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 3,
        "/entities/0/name": 3,
    }
    return mfl.RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})


def _entity(with_bad_index):
    entity = {
        "name": "widget",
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


def test_index_on_missing_column_gives_e211_naming_it(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_bad_index=True))
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e211 = [d for d in field(result, "diagnostics") if field(d, "code") == "E211"]
    assert len(e211) == 1, [str(d) for d in field(result, "diagnostics")]
    assert field(e211[0], "severity") == "error"
    assert "nme" in field(e211[0], "message")


def test_keys_store_declared_column_spelling(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_bad_index=False))
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert not [d for d in diags if field(d, "code") == "E211"], [str(d) for d in diags]
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.widget"]
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]
    uks = field(node, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]