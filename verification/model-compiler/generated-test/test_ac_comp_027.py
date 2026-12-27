# hotdocs-criterion: sha256:93f7e4e1b5190c9afd841152eaf70209cab4d1b3b31ad1eab7be7f1fa53a6a36
import importlib.util
import os
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# Local stand-ins with exactly the documented fields of the dependency types.


@dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class RawDocument:
    ref: ModelFileRef
    data: object
    positions: dict
    scalar_texts: dict = dc_field(default_factory=dict)


@dataclass
class ProjectConfig:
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
    postgres: dict


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _find_api_types():
    try:
        here = Path(model_compiler.__file__).resolve()
    except Exception:
        return None
    for parent in here.parents:
        if parent.name != "gen":
            continue
        base = parent / "api-types"
        flat = base / "api_types.py"
        path = flat if flat.is_file() else base / "api_types" / "__init__.py"
        if not path.is_file():
            return None
        existing = sys.modules.get("api_types")
        if existing is not None:
            ef = getattr(existing, "__file__", None)
            if ef and os.path.realpath(ef) == os.path.realpath(str(path)):
                return existing
        try:
            return load_module(str(path), "api_types")
        except Exception:
            return None
    return None


def _esc(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def positions_of(data):
    pos = {}
    counter = [1]

    def walk(value, ptr):
        pos[ptr] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, ptr + "/" + _esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, ptr + "/" + str(i))

    walk(data, "")
    return pos


def make_project(tmp_path):
    return ProjectConfig(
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


def make_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def make_doc(tmp_path, package, rel_path, data):
    if package == "shop":
        abs_path = str(Path(tmp_path) / rel_path)
    else:
        abs_path = str(Path(tmp_path) / "dmt_packages" / package / rel_path)
    ref = ModelFileRef(
        package=package,
        path=abs_path,
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=positions_of(data), scalar_texts={})


def shop_data(extra_column=None):
    columns = [
        {"name": "product_id", "type": "bigint", "primary_key": True},
        {"name": "slug", "type": "string(80)", "unique": True, "nullable": False},
    ]
    if extra_column is not None:
        columns.append(extra_column)
    return {"version": 1, "entities": [{"name": "product", "columns": columns}]}


def api_section(columns=None):
    resource = {
        "entity": "ref('product')",
        "path": "/products",
        "access": "public",
        "operations": {"list": {}},
    }
    if columns is not None:
        resource["columns"] = columns
    return {"resources": [resource]}


def api_data(columns=None):
    return {"version": 1, "api": api_section(columns)}


def run(docs, tmp_path):
    return model_compiler.compile_documents(docs, make_project(tmp_path), make_target())


def test_api_compiled_into_manifest(tmp_path):
    docs = [
        make_doc(tmp_path, "shop", "models/shop.yml", shop_data()),
        make_doc(tmp_path, "shop", "models/api.yml", api_data()),
    ]
    result = run(docs, tmp_path)
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    api_dict = field(manifest, "api")
    assert api_dict is not None
    api_types = _find_api_types()
    api = api_types.api_from_dict(api_dict) if api_types is not None else api_dict
    endpoints = field(api, "endpoints")
    assert len(endpoints) == 1
    assert field(endpoints[0], "name") == "list_product"
    assert list(field(endpoints[0], "columns")) == ["product_id", "slug"]


def test_without_api_yml_api_is_none(tmp_path):
    docs = [make_doc(tmp_path, "shop", "models/shop.yml", shop_data())]
    result = run(docs, tmp_path)
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "api") is None


def test_unknown_column_is_e402(tmp_path):
    api_doc = make_doc(
        tmp_path, "shop", "models/api.yml", api_data(["product_id", "slug", "colour"])
    )
    docs = [make_doc(tmp_path, "shop", "models/shop.yml", shop_data()), api_doc]
    result = run(docs, tmp_path)
    assert not result.ok
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    assert len(diags) == 1, [str(d) for d in diags]
    d = diags[0]
    assert field(d, "code") == "E402"
    assert field(d, "severity") == "error"
    assert field(d, "path") == "models/api.yml"
    assert field(d, "node") is None
    expected_line = api_doc.positions["/api/resources/0/columns/2"]
    assert field(d, "line") == expected_line


def test_second_api_section_is_e410(tmp_path):
    shop = shop_data()
    shop["api"] = api_section()
    shop_doc = make_doc(tmp_path, "shop", "models/shop.yml", shop)
    docs = [make_doc(tmp_path, "shop", "models/api.yml", api_data()), shop_doc]
    result = run(docs, tmp_path)
    diags = field(result, "diagnostics")
    e410 = [d for d in diags if field(d, "code") == "E410"]
    assert len(e410) == 1, [str(d) for d in diags]
    d = e410[0]
    assert field(d, "path") == "models/shop.yml"
    assert "models/api.yml" in field(d, "message")
    assert field(d, "line") == shop_doc.positions["/api"]


def test_unknown_type_reports_only_e205(tmp_path):
    docs = [
        make_doc(
            tmp_path,
            "shop",
            "models/shop.yml",
            shop_data({"name": "weight", "type": "not_a_real_type"}),
        ),
        make_doc(
            tmp_path, "shop", "models/api.yml", api_data(["product_id", "slug", "colour"])
        ),
    ]
    result = run(docs, tmp_path)
    assert not result.ok
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    codes = [field(d, "code") for d in diags]
    assert codes, codes
    assert set(codes) == {"E205"}, [str(d) for d in diags]


def test_api_in_other_package_is_w411(tmp_path):
    docs = [
        make_doc(tmp_path, "shop", "models/shop.yml", shop_data()),
        make_doc(tmp_path, "base", "models/base.yml", api_data()),
    ]
    result = run(docs, tmp_path)
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "api") is None
    diags = field(result, "diagnostics")
    w411 = [d for d in diags if field(d, "code") == "W411"]
    assert len(w411) == 1, [str(d) for d in diags]
    assert field(w411[0], "severity") == "warning"
    assert "base" in field(w411[0], "message")