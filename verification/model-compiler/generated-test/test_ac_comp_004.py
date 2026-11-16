import model_compiler

import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Locating and loading the real dependency type modules (for constructing
# ProjectConfig / TargetConfig / ModelFileRef / RawDocument), with a local
# structurally identical fallback.
# ---------------------------------------------------------------------------

def _tool_root():
    p = Path(model_compiler.__file__).resolve()
    for parent in p.parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dep(slug):
    root = _tool_root()
    if root is None:
        return None
    module_name = slug.replace("-", "_")
    candidates = [
        root / "gen" / slug / f"{module_name}.py",
        root / "gen" / slug / module_name / "__init__.py",
    ]
    for path in candidates:
        if path.is_file():
            key = f"_ac_comp_004_dep_{module_name}"
            if key in sys.modules:
                return sys.modules[key]
            try:
                spec = importlib.util.spec_from_file_location(key, str(path))
                module = importlib.util.module_from_spec(spec)
                sys.modules[key] = module
                spec.loader.exec_module(module)
                return module
            except Exception:
                sys.modules.pop(key, None)
                return None
    return None


@dataclasses.dataclass
class _ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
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
    data: dict
    positions: dict


def _cls(module, name, fallback):
    if module is not None and hasattr(module, name):
        return getattr(module, name)
    return fallback


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                counter[0] += 1
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                counter[0] += 1
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _make_inputs(tmp_path, data):
    pc_mod = _load_dep("project-config")
    loader_mod = _load_dep("model-file-loader")
    ProjectConfig = _cls(pc_mod, "ProjectConfig", _ProjectConfig)
    TargetConfig = _cls(pc_mod, "TargetConfig", _TargetConfig)
    ModelFileRef = _cls(loader_mod, "ModelFileRef", _ModelFileRef)
    RawDocument = _cls(loader_mod, "RawDocument", _RawDocument)

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_file = project_dir / "models" / "customer.yml"
    model_file.write_text("version: 1\n")

    project = ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    ref = ModelFileRef(
        package="shop",
        path=str(model_file),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    doc = RawDocument(ref=ref, data=data, positions=_positions(data))
    return [doc], project, target


def _email_domain():
    return {
        "name": "email",
        "type": "string(320)",
        "classification": "pii",
        "checks": ["{column} like '%@%'"],
    }


def _customer_columns():
    return [
        {"name": "email", "domain": "email"},
        {"name": "backup_email", "domain": "email", "classification": "confidential"},
    ]


def _find_column(node, name):
    for col in field(node, "columns"):
        if str(field(col, "name")).lower() == name.lower():
            return col
    raise AssertionError(f"column {name!r} not found in node")


def test_domain_adoption_resolves_type_classification_and_checks(tmp_path):
    data = {
        "version": 1,
        "domains": [_email_domain()],
        "entities": [{"name": "customer", "columns": _customer_columns()}],
    }
    docs, project, target = _make_inputs(tmp_path, data)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.customer" in nodes
    node = nodes["entity.shop.customer"]

    email = _find_column(node, "email")
    assert field(email, "type") == "string(320)"
    assert field(email, "classification") == "pii"

    backup = _find_column(node, "backup_email")
    assert field(backup, "type") == "string(320)"
    assert field(backup, "classification") == "confidential"

    checks = {field(c, "name"): field(c, "expression") for c in field(node, "checks")}
    assert "ck_customer_email_1" in checks, checks
    assert checks["ck_customer_email_1"] == "email like '%@%'"


def test_unknown_domain_is_e203(tmp_path):
    columns = _customer_columns() + [{"name": "other", "domain": "nope"}]
    data = {
        "version": 1,
        "domains": [_email_domain()],
        "entities": [{"name": "customer", "columns": columns}],
    }
    docs, project, target = _make_inputs(tmp_path, data)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    e203 = [
        d
        for d in diagnostics
        if field(d, "code") == "E203" and field(d, "severity") == "error"
    ]
    assert e203, [str(d) for d in diagnostics]
    assert any("nope" in str(field(d, "message")) for d in e203), [
        str(d) for d in e203
    ]
    assert field(result, "manifest") is None
    assert not field(result, "ok")