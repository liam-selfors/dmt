import importlib.util
import os
import sys
from dataclasses import dataclass, field as dc_field

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    path = os.path.abspath(model_compiler.__file__)
    cur = os.path.dirname(path)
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
    candidates = [
        os.path.join(root, "gen", slug, module_name + ".py"),
        os.path.join(root, "gen", slug, module_name, "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            key = "_test_ac_comp_012_" + module_name
            if key in sys.modules:
                return sys.modules[key]
            spec = importlib.util.spec_from_file_location(key, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                del sys.modules[key]
                return None
            return module
    return None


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
    data: dict
    positions: dict


@dataclass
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


@dataclass
class _TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict = dc_field(default_factory=dict)


def _classes():
    mfl = _load_dep("model-file-loader")
    pc = _load_dep("project-config")
    ref_cls = getattr(mfl, "ModelFileRef", None) or _ModelFileRef
    doc_cls = getattr(mfl, "RawDocument", None) or _RawDocument
    proj_cls = getattr(pc, "ProjectConfig", None) or _ProjectConfig
    tgt_cls = getattr(pc, "TargetConfig", None) or _TargetConfig
    return ref_cls, doc_cls, proj_cls, tgt_cls


def _project_and_target(tmp_path):
    _, _, proj_cls, tgt_cls = _classes()
    project = proj_cls(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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
    target = tgt_cls(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _doc(tmp_path, data):
    ref_cls, doc_cls, _, _ = _classes()
    ref = ref_cls(
        package="shop",
        path=str(tmp_path / "models" / "shop.yml"),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    positions = {"": 1, "/version": 1}
    return doc_cls(ref=ref, data=data, positions=positions)


def _customer():
    return {
        "name": "customer",
        "columns": [{"name": "id", "type": "bigint"}],
        "primary_key": ["id"],
    }


def _orders(col_name, col_type, fk):
    return {
        "name": "orders",
        "columns": [
            {"name": "order_id", "type": "bigint"},
            {"name": col_name, "type": col_type},
        ],
        "primary_key": ["order_id"],
        "foreign_keys": [fk],
    }


def _compile(tmp_path, data):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, data)
    return model_compiler.compile_documents([doc], project, target)


def _diags(result):
    return list(field(result, "diagnostics") or [])


def _codes(result):
    return [field(d, "code") for d in _diags(result)]


def _fk_case(tmp_path, col_name, col_type):
    data = {
        "version": 1,
        "entities": [
            _customer(),
            _orders(col_name, col_type, {
                "columns": [col_name],
                "references": "ref('customer')",
                "referenced_columns": ["id"],
            }),
        ],
    }
    return _compile(tmp_path, data)


def test_integer_fk_to_bigint_is_accepted(tmp_path):
    result = _fk_case(tmp_path, "customer_int", "integer")
    assert "E210" not in _codes(result), [str(d) for d in _diags(result)]
    assert field(result, "ok") is True, [str(d) for d in _diags(result)]
    assert field(result, "manifest") is not None


def _assert_e210(result, col_name, child_type_token):
    e210 = [d for d in _diags(result) if field(d, "code") == "E210"]
    assert len(e210) == 1, [str(d) for d in _diags(result)]
    d = e210[0]
    assert field(d, "severity") == "error"
    msg = field(d, "message")
    assert child_type_token in msg, msg
    assert "bigint" in msg, msg
    assert col_name in msg, msg
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_string_fk_to_bigint_gives_e210(tmp_path):
    result = _fk_case(tmp_path, "customer_str", "string")
    _assert_e210(result, "customer_str", "string")


def test_decimal_fk_to_bigint_gives_e210(tmp_path):
    result = _fk_case(tmp_path, "customer_dec", "decimal(10,2)")
    _assert_e210(result, "customer_dec", "decimal")


def test_all_together_two_e210(tmp_path):
    data = {
        "version": 1,
        "entities": [
            _customer(),
            {
                "name": "orders",
                "columns": [
                    {"name": "order_id", "type": "bigint"},
                    {"name": "c_int", "type": "integer"},
                    {"name": "c_str", "type": "string"},
                    {"name": "c_dec", "type": "decimal(10,2)"},
                    {"name": "c_reg", "type": "integer"},
                ],
                "primary_key": ["order_id"],
                "foreign_keys": [
                    {"columns": ["c_int"], "references": "ref('customer')",
                     "referenced_columns": ["id"]},
                    {"columns": ["c_str"], "references": "ref('customer')",
                     "referenced_columns": ["id"]},
                    {"columns": ["c_dec"], "references": "ref('customer')",
                     "referenced_columns": ["id"]},
                    {"columns": ["c_reg"], "references": "source('ext', 'region')",
                     "referenced_columns": ["region_id"]},
                ],
            },
        ],
        "sources": [
            {"name": "ext", "schema": "raw",
             "tables": [{"name": "region", "columns": []}]},
        ],
    }
    result = _compile(tmp_path, data)
    e210 = [field(d, "message") for d in _diags(result) if field(d, "code") == "E210"]
    assert len(e210) == 2, [str(d) for d in _diags(result)]
    assert any("c_str" in m and "string" in m and "bigint" in m for m in e210), e210
    assert any("c_dec" in m and "decimal" in m and "bigint" in m for m in e210), e210
    assert not any("c_int" in m for m in e210), e210
    assert not any("c_reg" in m or "region" in m for m in e210), e210


def test_fk_to_source_without_columns_skips_type_check(tmp_path):
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "order_id", "type": "bigint"},
                    {"name": "region_id", "type": "integer"},
                ],
                "primary_key": ["order_id"],
                "foreign_keys": [
                    {"columns": ["region_id"],
                     "references": "source('ext', 'region')",
                     "referenced_columns": ["region_id"]},
                ],
            },
        ],
        "sources": [
            {"name": "ext", "schema": "raw",
             "tables": [{"name": "region", "columns": []}]},
        ],
    }
    result = _compile(tmp_path, data)
    assert "E210" not in _codes(result), [str(d) for d in _diags(result)]