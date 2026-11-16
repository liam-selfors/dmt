import model_compiler

import dataclasses
import importlib.util
import os
import sys

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(model_compiler.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_dep(slug):
    root = _tool_root()
    if root is None:
        return None
    module_name = slug.replace("-", "_")
    base = os.path.join(root, "gen", slug)
    candidates = [
        os.path.join(base, module_name + ".py"),
        os.path.join(base, module_name, "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            key = "_test_ac_comp_018_" + module_name
            if key in sys.modules:
                return sys.modules[key]
            spec = importlib.util.spec_from_file_location(key, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                sys.modules.pop(key, None)
                return None
            return module
    return None


# Fallback dataclasses mirroring the documented shapes exactly.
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
    data: object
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
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def test_source_table_becomes_source_node(tmp_path):
    pc_mod = _load_dep("project-config")
    mfl_mod = _load_dep("model-file-loader")
    ProjectConfig = _cls(pc_mod, "ProjectConfig", _ProjectConfig)
    TargetConfig = _cls(pc_mod, "TargetConfig", _TargetConfig)
    ModelFileRef = _cls(mfl_mod, "ModelFileRef", _ModelFileRef)
    RawDocument = _cls(mfl_mod, "RawDocument", _RawDocument)

    project_dir = str(tmp_path / "proj")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)

    project = ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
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
    target = TargetConfig(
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
        "sources": [
            {
                "name": "erp",
                "schema": "erp_raw",
                "database": "lake",
                "tables": [
                    {
                        "name": "regions",
                        "columns": [
                            {"name": "region_id", "type": "int"},
                            {"name": "name", "type": "varchar(50)"},
                        ],
                        "primary_key": ["region_id"],
                    }
                ],
            }
        ],
    }
    abs_path = os.path.join(project_dir, "models", "erp.yml")
    ref = ModelFileRef(
        package="shop",
        path=abs_path,
        rel_path="models/erp.yml",
        model_path="models",
        rel_dir="",
    )
    doc = RawDocument(ref=ref, data=data, positions=_positions(data))

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    manifest = field(result, "manifest")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    assert manifest is not None

    nodes = field(manifest, "nodes")
    uid = "source.shop.erp.regions"
    assert uid in nodes, list(nodes)
    node = nodes[uid]

    assert field(node, "unique_id") == uid
    assert field(node, "resource_type") == "source"
    assert field(node, "source_name") == "erp"
    assert field(node, "schema") == "erp_raw"
    assert field(node, "database") == "lake"
    assert field(node, "name") == "regions"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["region_id", "name"]
    assert [field(c, "type") for c in columns] == ["integer", "string(50)"]

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_regions"
    assert list(field(pk, "columns")) == ["region_id"]

    assert list(field(node, "foreign_keys")) == []