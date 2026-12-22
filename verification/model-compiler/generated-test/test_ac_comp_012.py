# hotdocs-criterion: sha256:1c4b7adb96fa284af0710969cfbb831e8c20750f397dc9571afa19cd8239d4ed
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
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


FK_SPECS = {
    "int": {"columns": ["c_int"], "references": "ref('customer')"},
    "str": {"columns": ["c_str"], "references": "ref('customer')"},
    "dec": {"columns": ["c_dec"], "references": "ref('customer')"},
    "src": {
        "columns": ["c_src"],
        "references": "source('ext', 'region')",
        "referenced_columns": ["region_id"],
    },
}


def _compile(tmp_path, fk_keys):
    mfl = _load_dep("model-file-loader")
    pc = _load_dep("project-config")

    data = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [{"name": "id", "type": "bigint"}],
                "primary_key": ["id"],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "order_id", "type": "bigint"},
                    {"name": "c_int", "type": "integer"},
                    {"name": "c_str", "type": "string"},
                    {"name": "c_dec", "type": "decimal(10,2)"},
                    {"name": "c_src", "type": "integer"},
                ],
                "primary_key": ["order_id"],
                "foreign_keys": [dict(FK_SPECS[k]) for k in fk_keys],
            },
        ],
        "sources": [
            {
                "name": "ext",
                "schema": "raw",
                "tables": [
                    {"name": "region", "columns": [], "primary_key": ["region_id"]},
                ],
            }
        ],
    }

    models_dir = tmp_path / "models"
    models_dir.mkdir(exist_ok=True)
    file_path = models_dir / "model.yml"
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/model.yml",
        model_path="models",
        rel_dir="",
    )
    doc = mfl.RawDocument(ref=ref, data=data, positions=_positions(data))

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
    return model_compiler.compile_documents([doc], project, target)


def _errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def _e210(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E210"]


def _norm(text):
    return str(text).replace(" ", "").lower()


def test_integer_fk_to_bigint_is_accepted(tmp_path):
    result = _compile(tmp_path, ["int"])
    assert _e210(result) == []
    assert _errors(result) == [], [str(d) for d in _errors(result)]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_string_fk_to_bigint_gives_e210_naming_both_types(tmp_path):
    result = _compile(tmp_path, ["str"])
    diags = _e210(result)
    assert len(diags) == 1, [str(d) for d in field(result, "diagnostics")]
    msg = _norm(field(diags[0], "message"))
    assert "string" in msg
    assert "bigint" in msg
    assert "c_str" in msg
    assert field(diags[0], "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_decimal_fk_to_bigint_gives_e210_naming_both_types(tmp_path):
    result = _compile(tmp_path, ["dec"])
    diags = _e210(result)
    assert len(diags) == 1, [str(d) for d in field(result, "diagnostics")]
    msg = _norm(field(diags[0], "message"))
    assert "decimal(10,2)" in msg
    assert "bigint" in msg
    assert "c_dec" in msg
    assert field(diags[0], "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_fk_to_source_without_columns_is_accepted(tmp_path):
    result = _compile(tmp_path, ["src"])
    assert _e210(result) == []
    assert _errors(result) == [], [str(d) for d in _errors(result)]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_all_four_together_give_exactly_two_e210(tmp_path):
    result = _compile(tmp_path, ["int", "str", "dec", "src"])
    diags = _e210(result)
    assert len(diags) == 2, [str(d) for d in field(result, "diagnostics")]
    msgs = [_norm(field(d, "message")) for d in diags]
    str_msgs = [m for m in msgs if "c_str" in m]
    dec_msgs = [m for m in msgs if "c_dec" in m]
    assert len(str_msgs) == 1 and len(dec_msgs) == 1
    assert "string" in str_msgs[0] and "bigint" in str_msgs[0]
    assert "decimal(10,2)" in dec_msgs[0] and "bigint" in dec_msgs[0]
    for m in msgs:
        assert "c_int" not in m
        assert "c_src" not in m
    assert field(result, "ok") is False
    assert field(result, "manifest") is None