# hotdocs-criterion: sha256:3997897786593c8cd0481e2f61ffea5609537a0701f7279e502047d1bead4bbb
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


def _dep(slug):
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


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _make_inputs(tmp_path):
    pc = _dep("project-config")
    mfl = _dep("model-file-loader")

    project_dir = str(tmp_path.resolve())
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)

    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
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

    data = {
        "version": 1,
        "entities": [
            {
                "name": "t_ok",
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "c_int", "type": "integer", "default": "0"},
                    {"name": "c_dec", "type": "decimal(10,2)", "default": "-1.5"},
                    {"name": "c_str", "type": "string", "default": "'it''s'"},
                    {"name": "c_ts", "type": "timestamp", "default": "CURRENT_TIMESTAMP"},
                    {"name": "c_bool", "type": "boolean", "default": "true"},
                ],
            },
            {
                "name": "t_now",
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "c_now", "type": "timestamp", "default": "now()"},
                ],
            },
            {
                "name": "t_ident",
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "c_ident", "type": "string", "identity": True},
                ],
            },
        ],
    }

    ref = mfl.ModelFileRef(
        package="shop",
        path=os.path.join(project_dir, "models", "defaults.yml"),
        rel_path="models/defaults.yml",
        model_path="models",
        rel_dir="",
    )
    doc = mfl.RawDocument(ref=ref, data=data, positions=_positions(data))
    return [doc], project, target


def test_ac_comp_016_column_defaults_and_identity(tmp_path):
    docs, project, target = _make_inputs(tmp_path)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    codes = [field(d, "code") for d in errors]

    # "now()" gives E215 (exactly once: the five accepted defaults do not)
    e215 = [d for d in errors if field(d, "code") == "E215"]
    assert len(e215) == 1, [str(d) for d in diagnostics]
    node = field(e215[0], "node")
    assert node is None or node == "entity.shop.t_now", str(e215[0])

    # identity on a string column gives E213
    e213 = [d for d in errors if field(d, "code") == "E213"]
    assert len(e213) == 1, [str(d) for d in diagnostics]
    node = field(e213[0], "node")
    assert node is None or node == "entity.shop.t_ident", str(e213[0])

    # the first five defaults are accepted: no error is attributed to t_ok
    assert not any(field(d, "node") == "entity.shop.t_ok" for d in errors), [
        str(d) for d in errors
    ]
    assert set(codes) == {"E215", "E213"}, codes

    assert field(result, "ok") is False
    assert field(result, "manifest") is None