# hotdocs-criterion: sha256:a6f97266b0e7b6dd960524ecb41f58d66db4c790a8f109223479efa0dd34e46c
import dataclasses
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


def _find_gen():
    try:
        here = Path(model_compiler.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    for start in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        cand = start / "gen"
        if cand.is_dir():
            return cand
    return None


def _dep(slug):
    gen = _find_gen()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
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
        sys.modules.pop(module_name, None)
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


_CACHE = {}


def _mods():
    if not _CACHE:
        _CACHE["mfl"] = _dep("model-file-loader")
        _CACHE["pc"] = _dep("project-config")
    return _CACHE["mfl"], _CACHE["pc"]


def _cls(module, name, fallback):
    if module is not None and hasattr(module, name):
        return getattr(module, name)
    return fallback


def _project(tmp_path):
    _mfl, pc = _mods()
    cls = _cls(pc, "ProjectConfig", _ProjectConfig)
    return cls(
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


def _target():
    _mfl, pc = _mods()
    cls = _cls(pc, "TargetConfig", _TargetConfig)
    return cls(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _positions(value, pointer, acc, counter):
    counter[0] += 1
    acc[pointer] = counter[0]
    if isinstance(value, dict):
        for k, v in value.items():
            key = str(k).replace("~", "~0").replace("/", "~1")
            _positions(v, pointer + "/" + key, acc, counter)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _positions(v, pointer + "/" + str(i), acc, counter)


ACCEPTED = [
    ("c_zero", {"name": "c_zero", "type": "integer", "default": 0}, "0"),
    ("c_neg", {"name": "c_neg", "type": "decimal(10,2)", "default": -1.5}, "-1.5"),
    ("c_str", {"name": "c_str", "type": "string", "default": "'it''s'"}, None),
    ("c_ts", {"name": "c_ts", "type": "timestamp", "default": "CURRENT_TIMESTAMP"}, None),
    ("c_bool", {"name": "c_bool", "type": "boolean", "default": "true"}, None),
]
NOW_COL = ("c_now", {"name": "c_now", "type": "timestamp", "default": "now()"}, None)
IDENT_COL = ("c_ident", {"name": "c_ident", "type": "string", "identity": True}, None)


def _doc(tmp_path, cols):
    mfl, _pc = _mods()
    columns = [{"name": "id", "type": "bigint", "primary_key": True}]
    scalar_texts = {}
    for _name, spec, text in cols:
        idx = len(columns)
        columns.append(dict(spec))
        if text is not None:
            scalar_texts["/entities/0/columns/" + str(idx) + "/default"] = text
    data = {"version": 1, "entities": [{"name": "things", "columns": columns}]}
    positions = {}
    _positions(data, "", positions, [0])
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    abs_path = models / "things.yml"
    abs_path.write_text("version: 1\n")
    ref_cls = _cls(mfl, "ModelFileRef", _ModelFileRef)
    doc_cls = _cls(mfl, "RawDocument", _RawDocument)
    ref = ref_cls(
        package="shop",
        path=str(abs_path),
        rel_path="models/things.yml",
        model_path="models",
        rel_dir="",
    )
    return doc_cls(ref=ref, data=data, positions=positions, scalar_texts=scalar_texts)


def _compile(tmp_path, cols):
    doc = _doc(tmp_path, cols)
    return model_compiler.compile_documents([doc], _project(tmp_path), _target())


def _errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def test_first_five_defaults_are_accepted(tmp_path):
    result = _compile(tmp_path, ACCEPTED)
    errs = _errors(result)
    assert errs == [], [str(d) for d in errs]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_now_default_gives_e215(tmp_path):
    result = _compile(tmp_path, [NOW_COL])
    codes = [field(d, "code") for d in _errors(result)]
    assert codes == ["E215"], [str(d) for d in _errors(result)]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_identity_on_string_column_gives_e213(tmp_path):
    result = _compile(tmp_path, [IDENT_COL])
    codes = [field(d, "code") for d in _errors(result)]
    assert codes == ["E213"], [str(d) for d in _errors(result)]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_all_together(tmp_path):
    result = _compile(tmp_path, ACCEPTED + [NOW_COL, IDENT_COL])
    codes = sorted(field(d, "code") for d in _errors(result))
    assert codes == ["E213", "E215"], [str(d) for d in _errors(result)]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None