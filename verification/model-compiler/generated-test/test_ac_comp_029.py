# hotdocs-criterion: sha256:58ce475a38dbb4bf24a42e988e18b89b51d3ad47d3d77ea07ea96973c6850988
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_bases():
    bases = []
    try:
        bases.extend(Path(model_compiler.__file__).resolve().parents)
    except Exception:
        pass
    try:
        cwd = Path(os.getcwd()).resolve()
        bases.append(cwd)
        bases.extend(cwd.parents)
    except Exception:
        pass
    for entry in sys.path:
        try:
            p = Path(entry or ".").resolve()
        except Exception:
            continue
        bases.append(p)
        bases.extend(p.parents)
    return bases


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for base in _candidate_bases():
        gens = [base] if base.name == "gen" else [base / "gen"]
        for gen in gens:
            d = gen / slug
            flat = d / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = d / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


@dataclasses.dataclass
class _ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    fixture_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclasses.dataclass
class _TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


@dataclasses.dataclass(frozen=True)
class _ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclasses.dataclass
class _RawDocument:
    ref: object
    data: object
    positions: dict
    scalar_texts: dict = dataclasses.field(default_factory=dict)


@pytest.fixture(scope="module")
def deps():
    loader = _load_dep("model-file-loader")
    config = _load_dep("project-config")
    return {
        "ProjectConfig": getattr(config, "ProjectConfig", _ProjectConfig),
        "TargetConfig": getattr(config, "TargetConfig", _TargetConfig),
        "ModelFileRef": getattr(loader, "ModelFileRef", _ModelFileRef),
        "RawDocument": getattr(loader, "RawDocument", _RawDocument),
    }


def _project(deps, project_dir):
    return deps["ProjectConfig"](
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


def _target(deps):
    return deps["TargetConfig"](
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(deps, project_dir, columns):
    rel_path = "models/t.yml"
    ref = deps["ModelFileRef"](
        package="shop",
        path=str(Path(project_dir) / rel_path),
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [{"name": "t", "columns": columns}]}
    positions = {"": 1, "/version": 1, "/entities": 2, "/entities/0": 3,
                 "/entities/0/name": 3, "/entities/0/columns": 4}
    line = 5
    for i, col in enumerate(columns):
        positions["/entities/0/columns/" + str(i)] = line
        for key in col:
            positions["/entities/0/columns/" + str(i) + "/" + key] = line
            line += 1
    return deps["RawDocument"](ref=ref, data=data, positions=positions, scalar_texts={})


SAFE = [
    "gen_random_uuid()",
    "'a;b' || $x$--$x$",
    "E'it\\'s;'",
    '"semi;colon"',
]

UNSAFE = [
    ("1; drop table t", "; outside a string literal"),
    ("now() -- x", "-- outside a string literal"),
    ("now() /* x */", "/* outside a string literal"),
    ("'a\\'", "it can't be scanned"),
    ("'open", "it can't be scanned"),
    ("", "it is empty"),
    ("now()\n+ 1", "it spans more than one line"),
]


def test_safe_raw_defaults_compile_verbatim(deps, tmp_path):
    columns = [
        {"name": "c" + str(i + 1), "type": "string", "default": {"sql": text}}
        for i, text in enumerate(SAFE)
    ]
    doc = _doc(deps, tmp_path, columns)
    result = model_compiler.compile_documents(
        [doc], _project(deps, tmp_path), _target(deps)
    )
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    node = field(manifest, "nodes")["entity.shop.t"]
    cols = {field(c, "name"): c for c in field(node, "columns")}
    for i, text in enumerate(SAFE):
        col = cols["c" + str(i + 1)]
        assert field(col, "default") == text
        assert field(col, "default_sql") is True


@pytest.mark.parametrize("text,reason", UNSAFE)
def test_unsafe_raw_default_is_e215(deps, tmp_path, text, reason):
    columns = [{"name": "c1", "type": "string", "default": {"sql": text}}]
    doc = _doc(deps, tmp_path, columns)
    result = model_compiler.compile_documents(
        [doc], _project(deps, tmp_path), _target(deps)
    )
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    e215 = [d for d in diags if field(d, "code") == "E215"]
    assert len(e215) == 1, [str(d) for d in diags]
    d = e215[0]
    assert field(d, "severity") == "error"
    message = field(d, "message")
    assert "has an unsafe raw default" in message
    assert reason in message
    assert "c1" in message