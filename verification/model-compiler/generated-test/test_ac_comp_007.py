# hotdocs-criterion: sha256:0471d7cf4c660cd8975c8d41281136adeb2b64f599147360f9c716d93be5df5a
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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [0]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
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
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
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


def _doc(tmp_path, filename, data):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    abs_path = models / filename
    abs_path.write_text("# synthetic\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(abs_path),
        rel_path="models/" + filename,
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _compile(tmp_path, filename, entities):
    project, target = _project(tmp_path)
    data = {"version": 1, "entities": entities}
    doc = _doc(tmp_path, filename, data)
    return model_compiler.compile_documents([doc], project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")
            if field(d, "severity") == "error"]


def _column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column " + name + " not found")


def test_primary_key_forms_and_names(tmp_path):
    entities = [
        {"name": "a", "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "v", "type": "string"},
        ]},
        {"name": "b", "columns": [
            {"name": "x", "type": "integer"},
            {"name": "y", "type": "integer"},
            {"name": "z", "type": "string"},
        ], "primary_key": {"columns": ["x", "y"], "name": "pk_bee"}},
    ]
    result = _compile(tmp_path, "ab.yml", entities)
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    a = nodes["entity.shop.a"]
    pk_a = field(a, "primary_key")
    assert pk_a is not None
    assert field(pk_a, "name") == "pk_a"
    assert list(field(pk_a, "columns")) == ["id"]
    assert field(_column(a, "id"), "nullable") is False

    b = nodes["entity.shop.b"]
    pk_b = field(b, "primary_key")
    assert pk_b is not None
    assert field(pk_b, "name") == "pk_bee"
    assert list(field(pk_b, "columns")) == ["x", "y"]
    assert field(_column(b, "x"), "nullable") is False
    assert field(_column(b, "y"), "nullable") is False


def test_both_primary_key_forms_is_e214(tmp_path):
    entities = [
        {"name": "c", "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "v", "type": "string"},
        ], "primary_key": ["id"]},
    ]
    result = _compile(tmp_path, "c.yml", entities)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    assert "E214" in _codes(result), [str(d) for d in field(result, "diagnostics")]


def test_nullable_true_key_column_is_e212(tmp_path):
    entities = [
        {"name": "d", "columns": [
            {"name": "k", "type": "integer", "nullable": True},
            {"name": "v", "type": "string"},
        ], "primary_key": ["k"]},
    ]
    result = _compile(tmp_path, "d.yml", entities)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    assert "E212" in _codes(result), [str(d) for d in field(result, "diagnostics")]