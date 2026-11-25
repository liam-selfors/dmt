# hotdocs-criterion: sha256:97d803e0e302bc271304152eb0206a3f761734f2171d21d38ec2939d34dccbdd
import importlib.util
import sys
from pathlib import Path

import pytest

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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _configs(tmp_path):
    pc = _dep("project-config")
    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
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


def _doc(tmp_path, column):
    loader = _dep("model-file-loader")
    data = {
        "version": 1,
        "entities": [
            {
                "name": "t",
                "columns": [{"name": "id", "type": "integer"}, column],
                "primary_key": ["id"],
            }
        ],
    }
    ref = loader.ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / "m.yml"),
        rel_path="models/m.yml",
        model_path="models",
        rel_dir="",
    )
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


def _compile(tmp_path, column):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, column)
    return model_compiler.compile_documents([doc], project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


@pytest.mark.parametrize("default", ["0", "-1.5", "'it''s'", "CURRENT_TIMESTAMP", "true"])
def test_accepted_defaults(tmp_path, default):
    result = _compile(tmp_path, {"name": "c", "type": "string", "default": default})
    codes = _codes(result)
    assert "E215" not in codes
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    assert field(result, "manifest") is not None


def test_now_default_is_e215(tmp_path):
    result = _compile(tmp_path, {"name": "c", "type": "timestamp", "default": "now()"})
    assert "E215" in _codes(result)
    assert not result.ok
    assert field(result, "manifest") is None


def test_identity_on_string_is_e213(tmp_path):
    result = _compile(tmp_path, {"name": "c", "type": "string", "identity": True})
    assert "E213" in _codes(result)
    assert not result.ok
    assert field(result, "manifest") is None