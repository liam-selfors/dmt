# hotdocs-criterion: sha256:986c993ff7bc19f80398176b71bf714ded8a9b2479426825f8a460d9d73d7991
"""AC-COMP-029: raw `{sql: <text>}` defaults compile verbatim or give E215."""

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


def _dependency(slug):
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


TEXTS = [
    "gen_random_uuid()",
    "'a;b' || $x$--$x$",
    "E'it\\'s;'",
    '"semi;colon"',
    "1; drop table t",
    "now() -- x",
    "now() /* x */",
    "'a\\'",
    "'open",
    "",
    "now()\n+ 1",
]

REASONS = [
    "; outside a string literal",
    "-- outside a string literal",
    "/* outside a string literal",
    "it can't be scanned",
    "it can't be scanned",
    "it is empty",
    "it spans more than one line",
]


def _configs(tmp_path):
    project_config = _dependency("project-config")
    project = project_config.ProjectConfig(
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


def _doc(tmp_path, indexed_texts):
    loader = _dependency("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    path = models / "t.yml"
    path.write_text("version: 1\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(path),
        rel_path="models/t.yml",
        model_path="models",
        rel_dir="",
    )
    columns = [
        {"name": "c" + str(i), "type": "string", "default": {"sql": text}}
        for i, text in indexed_texts
    ]
    data = {"version": 1, "entities": [{"name": "t", "columns": columns}]}
    positions = {"": 1, "/version": 1, "/entities": 2, "/entities/0": 2}
    return loader.RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})


def test_safe_raw_defaults_compile_exactly(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, [(i + 1, TEXTS[i]) for i in range(4)])
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]
    cols = {field(c, "name"): c for c in field(node, "columns")}
    for i in range(4):
        col = cols["c" + str(i + 1)]
        assert field(col, "default") == TEXTS[i]
        assert field(col, "default_sql") is True


def test_unsafe_raw_defaults_give_e215(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, [(i + 1, TEXTS[i]) for i in range(len(TEXTS))])
    result = model_compiler.compile_documents([doc], project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    e215 = [d for d in diags if field(d, "code") == "E215"]
    messages = [field(d, "message") for d in e215]

    # The first four are accepted: no E215 names them.
    for i in range(1, 5):
        tag = "column c" + str(i) + " "
        assert not any(tag in m for m in messages), messages

    # The fifth to eleventh each give one E215 with the given reason.
    for offset, reason in enumerate(REASONS):
        idx = offset + 5
        tag = "column c" + str(idx) + " "
        mine = [m for m in messages if tag in m]
        assert len(mine) == 1, (idx, messages)
        msg = mine[0]
        assert "has an unsafe raw default" in msg, msg
        assert reason in msg, (idx, reason, msg)
        assert field(
            next(d for d in e215 if field(d, "message") == msg), "severity"
        ) == "error"