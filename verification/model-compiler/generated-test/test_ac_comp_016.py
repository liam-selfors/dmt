# hotdocs-criterion: sha256:97d803e0e302bc271304152eb0206a3f761734f2171d21d38ec2939d34dccbdd
"""AC-COMP-016: column default literals (E215) and identity on non-integer types (E213)."""
import importlib.util
import os
import sys
from dataclasses import dataclass, field as dc_field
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


# Local stand-ins with the documented field order and shapes, used only when
# the real dependency modules cannot be located on disk.
@dataclass
class _ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = ""
    profile: str = "shop"
    model_paths: list = dc_field(default_factory=lambda: ["models"])
    fixture_paths: list = dc_field(default_factory=lambda: ["fixtures"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dc_field(default_factory=dict)
    cli_vars: dict = dc_field(default_factory=dict)
    defaults: dict = dc_field(default_factory=lambda: {
        "schema": "main", "enforcement": "auto",
        "strict_constraints": False, "audit_schema": "main"})
    models: dict = dc_field(default_factory=dict)
    lint: dict = dc_field(default_factory=dict)
    quoting: dict = dc_field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dc_field(default_factory=list)
    on_apply_end: list = dc_field(default_factory=list)


@dataclass
class _TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=lambda: {"path": "dev.duckdb"})


@dataclass(frozen=True)
class _ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class _RawDocument:
    ref: object
    data: object
    positions: dict


def _find_repo_root():
    starts = [Path(model_compiler.__file__).resolve().parent, Path(os.getcwd()).resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and (p / "model-file-loader").is_dir():
                return p.parent
            if (p / "gen" / "model-file-loader").is_dir():
                return p
    return None


def _dependency(repo_root, slug):
    module_name = slug.replace("-", "_")
    base = repo_root / "gen" / slug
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


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )

    repo_root = _find_repo_root()
    project_config = _dependency(repo_root, "project-config") if repo_root else None
    loader = _dependency(repo_root, "model-file-loader") if repo_root else None

    if project_config is not None:
        project = project_config.load_project(str(proj))
        target = project_config.load_target(project, profiles_dir=str(proj))
    else:
        project = _ProjectConfig(project_dir=str(proj.resolve()))
        target = _TargetConfig()

    ref_cls = getattr(loader, "ModelFileRef", None) if loader is not None else None
    doc_cls = getattr(loader, "RawDocument", None) if loader is not None else None
    if ref_cls is None or doc_cls is None:
        ref_cls, doc_cls = _ModelFileRef, _RawDocument

    def make_doc(columns, entity_name="things"):
        data = {
            "version": 1,
            "entities": [{"name": entity_name, "columns": columns}],
        }
        ref = ref_cls(
            package="shop",
            path=str(proj / "models" / "things.yml"),
            rel_path="models/things.yml",
            model_path="models",
            rel_dir="",
        )
        return doc_cls(ref=ref, data=data, positions=_positions(data))

    def compile_docs(docs):
        if repo_root is not None:
            return model_compiler.compile_documents(docs, project, target, repo_root=str(repo_root))
        return model_compiler.compile_documents(docs, project, target)

    return make_doc, compile_docs


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


VALID_COLUMNS = [
    {"name": "id", "type": "integer", "default": "0"},
    {"name": "amount", "type": "decimal(10,2)", "default": "-1.5"},
    {"name": "label", "type": "string", "default": "'it''s'"},
    {"name": "created_at", "type": "timestamp", "default": "CURRENT_TIMESTAMP"},
    {"name": "active", "type": "boolean", "default": "true"},
]


def test_first_five_defaults_accepted(setup):
    make_doc, compile_docs = setup
    result = compile_docs([make_doc(VALID_COLUMNS)])
    assert "E215" not in _codes(result)
    assert "E213" not in _codes(result)
    assert _error_codes(result) == []
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_now_default_gives_e215(setup):
    make_doc, compile_docs = setup
    cols = [{"name": "id", "type": "integer"},
            {"name": "updated_at", "type": "timestamp", "default": "now()"}]
    result = compile_docs([make_doc(cols)])
    assert "E215" in _error_codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_identity_on_string_gives_e213(setup):
    make_doc, compile_docs = setup
    cols = [{"name": "id", "type": "integer"},
            {"name": "code", "type": "string", "identity": True}]
    result = compile_docs([make_doc(cols)])
    assert "E213" in _error_codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_combined_document(setup):
    make_doc, compile_docs = setup
    cols = list(VALID_COLUMNS) + [
        {"name": "updated_at", "type": "timestamp", "default": "now()"},
        {"name": "code", "type": "string", "identity": True},
    ]
    result = compile_docs([make_doc(cols)])
    errors = _error_codes(result)
    assert errors.count("E215") == 1
    assert errors.count("E213") == 1
    assert field(result, "manifest") is None