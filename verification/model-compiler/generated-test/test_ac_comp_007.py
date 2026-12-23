# hotdocs-criterion: sha256:85ddc7cd38a55c5c268adcea48afbfa771c9d67e5f14f947d61183c9bc1f0e43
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


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(pc, tmp_path):
    return pc.ProjectConfig(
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


def _target(pc):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(mfl, tmp_path, filename, data):
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    fpath = models / filename
    fpath.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(fpath.resolve()),
        rel_path="models/" + filename,
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_comp_007_primary_key_forms(tmp_path):
    mfl = _load_dep("model-file-loader")
    pc = _load_dep("project-config")
    project = _project(pc, tmp_path)
    target = _target(pc)

    # a and b: valid primary keys
    good = {
        "version": 1,
        "entities": [
            {
                "name": "a",
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "label", "type": "string"},
                ],
            },
            {
                "name": "b",
                "columns": [
                    {"name": "x", "type": "bigint"},
                    {"name": "y", "type": "bigint"},
                    {"name": "z", "type": "string"},
                ],
                "primary_key": {"columns": ["x", "y"], "name": "pk_bee"},
            },
        ],
    }
    result = model_compiler.compile_documents(
        [_doc(mfl, tmp_path, "good.yml", good)], project, target
    )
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

    # c: both forms -> E214
    both = {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "v", "type": "string"},
                ],
                "primary_key": ["id"],
            }
        ],
    }
    result_c = model_compiler.compile_documents(
        [_doc(mfl, tmp_path, "both.yml", both)], project, target
    )
    assert field(result_c, "ok") is False
    assert field(result_c, "manifest") is None
    assert "E214" in _codes(result_c), [str(d) for d in field(result_c, "diagnostics")]

    # d: key column explicitly nullable true -> E212
    nullable_key = {
        "version": 1,
        "entities": [
            {
                "name": "d",
                "columns": [
                    {"name": "k", "type": "bigint", "primary_key": True, "nullable": True},
                    {"name": "v", "type": "string"},
                ],
            }
        ],
    }
    result_d = model_compiler.compile_documents(
        [_doc(mfl, tmp_path, "nullable.yml", nullable_key)], project, target
    )
    assert field(result_d, "ok") is False
    assert field(result_d, "manifest") is None
    assert "E212" in _codes(result_d), [str(d) for d in field(result_d, "diagnostics")]