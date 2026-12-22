# hotdocs-criterion: sha256:00c30d7a1bffc3372e7c816b638941949451536f5b3ef7a89e50e75f3d4d96b3
"""AC-COMP-027: the compiler compiles the project's api section (R-COMP-022)."""

import copy
import importlib.util
import os
import sys
import types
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


def _gen_dirs():
    found = []
    here = Path(model_compiler.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            found.append(p)
    for p in here.parents:
        cand = p / "gen"
        if cand.is_dir():
            found.append(cand)
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        found.append(cand)
    return found


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    result = None
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        path = path.resolve()
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path:
                result = existing
                break
        try:
            result = load_module(str(path), module_name)
            break
        except Exception:
            result = None
    _CACHE[slug] = result
    return result


def _dep_class(dep_slug, class_name):
    mod = _dep(dep_slug)
    if mod is not None and hasattr(mod, class_name):
        return getattr(mod, class_name)
    return None


def _build(dep_slug_, class_name_, /, **kwargs):
    klass = _dep_class(dep_slug_, class_name_)
    if klass is not None:
        return klass(**kwargs)
    return types.SimpleNamespace(**kwargs)


def _escape(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def positions_for(data):
    """Positions of a block-style YAML rendering of data: one line per key
    and per scalar list item; a container value starts on the line after
    its key; a mapping item of a list starts on its first key's line."""
    positions = {}
    line = [0]

    def walk(value, pointer):
        start = None
        if isinstance(value, dict):
            for k, v in value.items():
                child = pointer + "/" + _escape(k)
                line[0] += 1
                if start is None:
                    start = line[0]
                if isinstance(v, (dict, list)) and v:
                    walk(v, child)
                else:
                    positions[child] = line[0]
        elif isinstance(value, list):
            for i, v in enumerate(value):
                child = pointer + "/" + str(i)
                if isinstance(v, (dict, list)) and v:
                    first = walk(v, child)
                    if start is None:
                        start = first
                else:
                    line[0] += 1
                    if start is None:
                        start = line[0]
                    positions[child] = line[0]
        positions[pointer] = start
        return start

    walk(data, "")
    positions[""] = 1
    return positions


def make_project(project_dir):
    return _build(
        "project-config",
        "ProjectConfig",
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


def make_target():
    return _build(
        "project-config",
        "TargetConfig",
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def make_doc(root_dir, package, rel_path, data):
    if rel_path.startswith("models/"):
        rel_dir = os.path.dirname(rel_path[len("models/"):])
    else:
        rel_dir = ""
    ref = _build(
        "model-file-loader",
        "ModelFileRef",
        package=package,
        path=str(Path(root_dir) / rel_path),
        rel_path=rel_path,
        model_path="models",
        rel_dir=rel_dir,
    )
    return _build(
        "model-file-loader",
        "RawDocument",
        ref=ref,
        data=data,
        positions=positions_for(data),
    )


def shop_data(extra_columns=None, with_api=False):
    columns = [
        {"name": "product_id", "type": "bigint", "primary_key": True},
        {"name": "slug", "type": "string(80)", "unique": True, "nullable": False},
    ]
    if extra_columns:
        columns.extend(extra_columns)
    data = {
        "version": 1,
        "entities": [{"name": "product", "columns": columns}],
    }
    if with_api:
        data["api"] = api_section()
    return data


def api_section(columns=None):
    resource = {
        "entity": "ref('product')",
        "path": "/products",
        "access": "public",
    }
    if columns is not None:
        resource["columns"] = list(columns)
    resource["operations"] = {"list": {}}
    return {"resources": [resource]}


def api_data(columns=None):
    return {"version": 1, "api": api_section(columns)}


@pytest.fixture
def env(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    return {
        "dir": project_dir,
        "project": make_project(project_dir),
        "target": make_target(),
    }


def compile_docs(env, docs):
    return model_compiler.compile_documents(docs, env["project"], env["target"])


def codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_api_section_compiles_to_one_list_endpoint(env):
    docs = [
        make_doc(env["dir"], "shop", "models/shop.yml", shop_data()),
        make_doc(env["dir"], "shop", "models/api.yml", api_data()),
    ]
    result = compile_docs(env, docs)
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    api_dict = field(manifest, "api")
    assert api_dict is not None
    api_types = _dep("api-types")
    assert api_types is not None, "api-types could not be loaded"
    api = api_types.api_from_dict(copy.deepcopy(api_dict))
    endpoints = field(api, "endpoints")
    assert len(endpoints) == 1
    endpoint = endpoints[0]
    assert field(endpoint, "name") == "list_product"
    assert list(field(endpoint, "columns")) == ["product_id", "slug"]


def test_without_api_document_manifest_api_is_none(env):
    docs = [make_doc(env["dir"], "shop", "models/shop.yml", shop_data())]
    result = compile_docs(env, docs)
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "api") is None


def test_unknown_resource_column_is_e402_at_its_line(env):
    api_doc = make_doc(
        env["dir"], "shop", "models/api.yml",
        api_data(columns=["product_id", "slug", "colour"]),
    )
    docs = [
        make_doc(env["dir"], "shop", "models/shop.yml", shop_data()),
        api_doc,
    ]
    result = compile_docs(env, docs)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diagnostics = field(result, "diagnostics")
    assert len(diagnostics) == 1, [str(d) for d in diagnostics]
    diag = diagnostics[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "code") == "E402"
    assert field(diag, "path") == "models/api.yml"
    assert field(diag, "node") is None
    positions = field(api_doc, "positions")
    data = field(api_doc, "data")
    assert data["api"]["resources"][0]["columns"][2] == "colour"
    colour_line = positions["/api/resources/0/columns/2"]
    assert field(diag, "line") == colour_line


def test_second_api_section_is_e410_at_second_document(env):
    shop_doc = make_doc(
        env["dir"], "shop", "models/shop.yml", shop_data(with_api=True)
    )
    docs = [
        make_doc(env["dir"], "shop", "models/api.yml", api_data()),
        shop_doc,
    ]
    result = compile_docs(env, docs)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diagnostics = field(result, "diagnostics")
    e410 = [d for d in diagnostics if field(d, "code") == "E410"]
    assert len(e410) == 1, [str(d) for d in diagnostics]
    diag = e410[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "path") == "models/shop.yml"
    assert "models/api.yml" in field(diag, "message")
    assert field(diag, "line") == field(shop_doc, "positions")["/api"]


def test_unknown_type_reports_only_e205(env):
    docs = [
        make_doc(
            env["dir"], "shop", "models/shop.yml",
            shop_data(extra_columns=[{"name": "weight", "type": "nosuchtype"}]),
        ),
        make_doc(
            env["dir"], "shop", "models/api.yml",
            api_data(columns=["product_id", "slug", "colour"]),
        ),
    ]
    result = compile_docs(env, docs)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diagnostics = field(result, "diagnostics")
    error_codes = [
        field(d, "code") for d in diagnostics if field(d, "severity") == "error"
    ]
    assert error_codes == ["E205"], [str(d) for d in diagnostics]
    assert "E402" not in codes(result)


def test_api_section_of_installed_package_is_w411(env):
    base_root = env["dir"] / "dmt_packages" / "base"
    docs = [
        make_doc(env["dir"], "shop", "models/shop.yml", shop_data()),
        make_doc(base_root, "base", "models/api.yml", api_data()),
    ]
    result = compile_docs(env, docs)
    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "api") is None
    assert len(diagnostics) == 1, [str(d) for d in diagnostics]
    diag = diagnostics[0]
    assert field(diag, "severity") == "warning"
    assert field(diag, "code") == "W411"
    assert "base" in field(diag, "message")