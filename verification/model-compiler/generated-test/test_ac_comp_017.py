# hotdocs-criterion: sha256:93a150931c5a683a56f18b46e1a0edfcc7b11c4c9e71fa8f2418b1881a69341b
"""AC-COMP-017: constraint/index names must be unique per schema (E217)."""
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


def _project(project_dir):
    pc = _dep("project-config")
    return pc.ProjectConfig(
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
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
            "constraint_validation": "immediate",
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
        type="postgres",
        schema="public",
        database="shopdb",
        threads=4,
        credentials={"host": "localhost", "user": "u", "port": 5432, "dbname": "shopdb"},
    )


def _entity(name, schema):
    return {
        "name": name,
        "schema": schema,
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False},
            {"name": "label", "type": "string"},
        ],
        "indexes": [{"name": "ix_shared", "columns": ["id"]}],
    }


def _doc(project_dir, entities):
    mfl = _dep("model-file-loader")
    models = Path(project_dir) / "models"
    models.mkdir(parents=True, exist_ok=True)
    abs_path = models / "m.yml"
    abs_path.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(abs_path),
        rel_path="models/m.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": entities}
    positions = {"": 1, "/version": 1, "/entities": 2}
    for i in range(len(entities)):
        positions["/entities/" + str(i)] = 3 + i * 10
        positions["/entities/" + str(i) + "/name"] = 3 + i * 10
    return mfl.RawDocument(ref=ref, data=data, positions=positions)


def _e217(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E217"]


def test_ac_comp_017_same_schema_pair_one_e217_different_schemas_none(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    project = _project(project_dir)
    target = _target()

    # First pair: both in schema core, sharing index name ix_shared.
    # Second pair: different schemas, sharing index name ix_shared.
    doc = _doc(
        project_dir,
        [
            _entity("alpha", "core"),
            _entity("beta", "core"),
            _entity("gamma", "sales"),
            _entity("delta", "ops"),
        ],
    )
    result = model_compiler.compile_documents([doc], project, target)
    e217 = _e217(result)
    assert len(e217) == 1, [str(d) for d in field(result, "diagnostics")]
    diag = e217[0]
    assert field(diag, "severity") == "error"
    node = field(diag, "node")
    assert node == "entity.shop.beta", str(diag)
    assert field(result, "manifest") is None

    # Second pair alone: no E217.
    project_dir2 = tmp_path / "proj2"
    project_dir2.mkdir()
    project2 = _project(project_dir2)
    doc2 = _doc(
        project_dir2,
        [_entity("gamma", "sales"), _entity("delta", "ops")],
    )
    result2 = model_compiler.compile_documents([doc2], project2, target)
    assert _e217(result2) == [], [str(d) for d in field(result2, "diagnostics")]