# hotdocs-criterion: sha256:8bd75c2f30fdbbf19de89351eb8b94a728c6446e49b885a2f30d681d469ecebf
import importlib.util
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


def load_dep(slug):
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


def _project(tmp_path):
    pc = load_dep("project-config")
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
        postgres={"extensions": []},
    )


def _target():
    pc = load_dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


GOOD_COLUMNS = [
    {"name": "id", "type": "bigint", "nullable": False},
    {"name": "d_zero", "type": "integer", "default": 0},
    {"name": "d_neg", "type": "decimal(10,2)", "default": -1.5},
    {"name": "d_str", "type": "string", "default": "'it''s'"},
    {"name": "d_ts", "type": "timestamp", "default": "CURRENT_TIMESTAMP"},
    {"name": "d_true", "type": "boolean", "default": "true"},
]

SCALAR_TEXTS = {
    "/entities/0/columns/1/default": "0",
    "/entities/0/columns/2/default": "-1.5",
}


def _doc(tmp_path, columns):
    mfl = load_dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    data = {
        "version": 1,
        "entities": [
            {"name": "orders", "columns": columns, "primary_key": ["id"]},
        ],
    }
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(models / "orders.yml"),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(
        ref=ref,
        data=data,
        positions=_positions(data),
        scalar_texts=dict(SCALAR_TEXTS),
    )


def _diags(result):
    return list(field(result, "diagnostics"))


def test_first_five_defaults_accepted(tmp_path):
    columns = [dict(c) for c in GOOD_COLUMNS]
    doc = _doc(tmp_path, columns)
    result = model_compiler.compile_documents([doc], _project(tmp_path), _target())
    diags = _diags(result)
    codes = [field(d, "code") for d in diags]
    assert "E215" not in codes, [str(d) for d in diags]
    assert "E213" not in codes, [str(d) for d in diags]
    assert result.ok, [str(d) for d in diags]
    assert field(result, "manifest") is not None


def test_now_gives_e215_and_string_identity_gives_e213(tmp_path):
    columns = [dict(c) for c in GOOD_COLUMNS]
    columns.append({"name": "d_now", "type": "timestamp", "default": "now()"})
    columns.append({"name": "s_ident", "type": "string", "identity": True})
    doc = _doc(tmp_path, columns)
    result = model_compiler.compile_documents([doc], _project(tmp_path), _target())
    diags = _diags(result)
    rendered = [str(d) for d in diags]

    e215 = [d for d in diags if field(d, "code") == "E215"]
    e213 = [d for d in diags if field(d, "code") == "E213"]

    assert len(e215) == 1, rendered
    msg215 = field(e215[0], "message")
    assert "d_now" in msg215 or "now()" in msg215, rendered
    assert field(e215[0], "severity") == "error"
    for name in ("d_zero", "d_neg", "d_str", "d_ts", "d_true"):
        assert name not in msg215, rendered

    assert len(e213) == 1, rendered
    assert field(e213[0], "severity") == "error"

    assert not result.ok
    assert field(result, "manifest") is None