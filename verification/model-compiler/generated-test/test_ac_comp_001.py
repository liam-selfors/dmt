import dataclasses
import importlib.util
import os
import sys

import model_compiler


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
    mod_name = slug.replace("-", "_")
    candidates = [
        os.path.join(root, "gen", slug, mod_name + ".py"),
        os.path.join(root, "gen", slug, mod_name, "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            key = "_ac_comp_001_" + mod_name
            try:
                spec = importlib.util.spec_from_file_location(key, path)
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
    data: object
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
    loader = _load_dep("model-file-loader")
    config = _load_dep("project-config")
    ref_cls = getattr(loader, "ModelFileRef", None) if loader else None
    doc_cls = getattr(loader, "RawDocument", None) if loader else None
    proj_cls = getattr(config, "ProjectConfig", None) if config else None
    tgt_cls = getattr(config, "TargetConfig", None) if config else None
    return (
        ref_cls or _ModelFileRef,
        doc_cls or _RawDocument,
        proj_cls or _ProjectConfig,
        tgt_cls or _TargetConfig,
    )


def _build(cls, fallback, **kwargs):
    try:
        return cls(**kwargs)
    except Exception:
        return fallback(**kwargs)


def test_ac_comp_001_schema_error_becomes_e102_and_other_doc_unaffected(tmp_path):
    RefCls, DocCls, ProjCls, TgtCls = _types()
    project_dir = str(tmp_path / "proj")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)

    project = _build(
        ProjCls, _ProjectConfig,
        name="shop", version="0.1.0", project_dir=project_dir, profile="shop",
        model_paths=["models"], target_path="target",
        packages_install_path="dmt_packages", vars={}, cli_vars={},
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={}, lint={}, quoting={"identifier": False},
        on_apply_start=[], on_apply_end=[],
    )
    target = _build(
        TgtCls, _TargetConfig,
        profile_name="shop", target_name="dev", type="duckdb", schema="main",
        database=None, threads=4, credentials={"path": "dev.duckdb"},
    )

    # Bad document:
    # 1 version: 1
    # 2 entities:
    # 3   - name: bad_entity
    # 4     columns:
    # 5       - name: id
    # 6         type: integer
    # 7         nullable: "yes"
    bad_ref = _build(
        RefCls, _ModelFileRef,
        package="shop", path=os.path.join(project_dir, "models", "bad.yml"),
        rel_path="models/bad.yml", model_path="models", rel_dir="",
    )
    bad_data = {
        "version": 1,
        "entities": [
            {"name": "bad_entity",
             "columns": [{"name": "id", "type": "integer", "nullable": "yes"}]}
        ],
    }
    bad_positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/0/nullable": 7,
    }
    bad_doc = _build(DocCls, _RawDocument, ref=bad_ref, data=bad_data,
                     positions=bad_positions)

    # Valid document:
    # 1 version: 1
    # 2 entities:
    # 3   - name: customer
    # 4     columns:
    # 5       - name: customer_id
    # 6         type: bigint
    # 7         primary_key: true
    # 8       - name: email
    # 9         type: string
    good_ref = _build(
        RefCls, _ModelFileRef,
        package="shop", path=os.path.join(project_dir, "models", "customer.yml"),
        rel_path="models/customer.yml", model_path="models", rel_dir="",
    )
    good_data = {
        "version": 1,
        "entities": [
            {"name": "customer",
             "columns": [
                 {"name": "customer_id", "type": "bigint", "primary_key": True},
                 {"name": "email", "type": "string"},
             ]}
        ],
    }
    good_positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/0/primary_key": 7,
        "/entities/0/columns/1": 8,
        "/entities/0/columns/1/name": 8,
        "/entities/0/columns/1/type": 9,
    }
    good_doc = _build(DocCls, _RawDocument, ref=good_ref, data=good_data,
                      positions=good_positions)

    result = model_compiler.compile_documents([bad_doc, good_doc], project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    d = e102[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == 7
    assert field(d, "path") == "models/bad.yml"

    for diag in diagnostics:
        assert field(diag, "path") != "models/customer.yml", str(diag)
        assert field(diag, "node") != "entity.shop.customer", str(diag)