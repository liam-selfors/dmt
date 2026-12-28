# hotdocs-criterion: sha256:248d3cc753824d9373aa0716537a98df1ba3261aafaa16a33f2ca6272698d9fd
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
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


def _positions(value, pointer, positions, counter):
    positions[pointer] = counter[0]
    counter[0] += 1
    if isinstance(value, dict):
        for key, item in value.items():
            seg = str(key).replace("~", "~0").replace("/", "~1")
            _positions(item, pointer + "/" + seg, positions, counter)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _positions(item, pointer + "/" + str(index), positions, counter)


def make_project(tmp_path):
    pc = load_dependency("project-config")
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
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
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


def make_doc(tmp_path, entities, file_name):
    mfl = load_dependency("model-file-loader")
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    file_path = models_dir / file_name
    file_path.write_text("version: 1\n")
    data = {"version": 1, "entities": entities}
    positions = {}
    _positions(data, "", positions, [1])
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/" + file_name,
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})


def entity_a():
    return {
        "name": "a",
        "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "label", "type": "string"},
        ],
    }


def entity_b():
    return {
        "name": "b",
        "columns": [
            {"name": "x", "type": "integer"},
            {"name": "y", "type": "integer"},
            {"name": "note", "type": "string"},
        ],
        "primary_key": {"columns": ["x", "y"], "name": "pk_bee"},
    }


def entity_c():
    return {
        "name": "c",
        "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "v", "type": "string"},
        ],
        "primary_key": ["id"],
    }


def entity_d():
    return {
        "name": "d",
        "columns": [
            {"name": "k", "type": "integer", "nullable": True},
            {"name": "v", "type": "string"},
        ],
        "primary_key": ["k"],
    }


def codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def error_codes(result):
    return [field(d, "code") for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def test_primary_key_forms_name_and_nullability(tmp_path):
    project, target = make_project(tmp_path)
    doc = make_doc(tmp_path, [entity_a(), entity_b()], "ab.yml")
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    a = nodes["entity.shop.a"]
    pk_a = field(a, "primary_key")
    assert pk_a is not None
    assert field(pk_a, "name") == "pk_a"
    assert list(field(pk_a, "columns")) == ["id"]
    id_col = next(c for c in field(a, "columns") if field(c, "name") == "id")
    assert field(id_col, "nullable") is False

    b = nodes["entity.shop.b"]
    pk_b = field(b, "primary_key")
    assert pk_b is not None
    assert field(pk_b, "name") == "pk_bee"
    assert list(field(pk_b, "columns")) == ["x", "y"]
    for col in field(b, "columns"):
        if field(col, "name") in ("x", "y"):
            assert field(col, "nullable") is False


def test_both_forms_is_e214(tmp_path):
    project, target = make_project(tmp_path)
    doc = make_doc(tmp_path, [entity_c()], "c.yml")
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    assert "E214" in error_codes(result), codes(result)


def test_nullable_key_column_is_e212(tmp_path):
    project, target = make_project(tmp_path)
    doc = make_doc(tmp_path, [entity_d()], "d.yml")
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    assert "E212" in error_codes(result), codes(result)


def test_all_four_entities_together(tmp_path):
    project, target = make_project(tmp_path)
    doc = make_doc(tmp_path, [entity_a(), entity_b(), entity_c(), entity_d()], "all.yml")
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    errs = error_codes(result)
    assert "E214" in errs, codes(result)
    assert "E212" in errs, codes(result)