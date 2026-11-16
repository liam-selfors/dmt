import model_compiler

import dataclasses
import importlib.util
import json
import os
import sys
from pathlib import Path


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(os.path.abspath(model_compiler.__file__))
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dep(slug):
    root = _tool_root()
    if root is None:
        return None
    module_name = slug.replace("-", "_")
    candidates = [
        root / "gen" / slug / (module_name + ".py"),
        root / "gen" / slug / module_name / "__init__.py",
    ]
    for path in candidates:
        if path.is_file():
            key = "_ac_comp_011_" + module_name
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


def _types():
    mfl = _load_dep("model-file-loader")
    pc = _load_dep("project-config")
    ref_cls = getattr(mfl, "ModelFileRef", None) if mfl else None
    doc_cls = getattr(mfl, "RawDocument", None) if mfl else None
    proj_cls = getattr(pc, "ProjectConfig", None) if pc else None
    tgt_cls = getattr(pc, "TargetConfig", None) if pc else None
    return (
        ref_cls or _ModelFileRef,
        doc_cls or _RawDocument,
        proj_cls or _ProjectConfig,
        tgt_cls or _TargetConfig,
    )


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


def _customer():
    return {
        "name": "customer",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "email", "type": "string"},
            {"name": "name", "type": "string"},
        ],
        "primary_key": ["id"],
        "unique_keys": [{"columns": ["email"]}],
    }


def _orders(foreign_keys):
    return {
        "name": "orders",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "customer_id", "type": "bigint"},
            {"name": "customer_email", "type": "string"},
            {"name": "customer_name", "type": "string"},
            {"name": "a", "type": "bigint"},
            {"name": "b", "type": "bigint"},
        ],
        "primary_key": ["id"],
        "foreign_keys": foreign_keys,
    }


def _compile(tmp_path, foreign_keys):
    ref_cls, doc_cls, proj_cls, tgt_cls = _types()
    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    data = {"version": 1, "entities": [_customer(), _orders(foreign_keys)]}
    file_path = models_dir / "shop.yml"
    file_path.write_text(json.dumps(data, indent=2) + "\n")

    ref = ref_cls(
        package="shop",
        path=str(file_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    doc = doc_cls(ref=ref, data=data, positions=_positions(data))
    project = proj_cls(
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
    target = tgt_cls(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    repo_root = tmp_path / "repo"
    repo_root.mkdir(exist_ok=True)
    return model_compiler.compile_documents(
        [doc], project, target, repo_root=str(repo_root)
    )


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _errors(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def _lower(cols):
    return [str(c).lower() for c in cols]


def test_unset_referenced_columns_default_and_unique_key_accepted(tmp_path):
    fks = [
        {"columns": ["customer_id"], "references": "ref('customer')"},
        {
            "columns": ["customer_email"],
            "references": "ref('customer')",
            "referenced_columns": ["email"],
        },
    ]
    result = _compile(tmp_path, fks)
    assert _errors(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    by_cols = {}
    for fk in field(orders, "foreign_keys"):
        by_cols[tuple(_lower(field(fk, "columns")))] = fk
    assert ("customer_id",) in by_cols
    assert ("customer_email",) in by_cols
    first = by_cols[("customer_id",)]
    second = by_cols[("customer_email",)]
    assert _lower(field(first, "referenced_columns")) == ["id"]
    assert field(first, "ref_unique_id") == "entity.shop.customer"
    assert _lower(field(second, "referenced_columns")) == ["email"]
    assert field(second, "ref_unique_id") == "entity.shop.customer"


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    fks = [
        {
            "columns": ["customer_name"],
            "references": "ref('customer')",
            "referenced_columns": ["name"],
        },
    ]
    result = _compile(tmp_path, fks)
    assert "E208" in _codes(result), [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_column_count_mismatch_gives_e209(tmp_path):
    fks = [
        {
            "columns": ["a", "b"],
            "references": "ref('customer')",
            "referenced_columns": ["id"],
        },
    ]
    result = _compile(tmp_path, fks)
    assert "E209" in _codes(result), [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None