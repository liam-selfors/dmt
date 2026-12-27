# hotdocs-criterion: sha256:b480ebd4b0c915b5ef8045e48289ae2299afb026852efd2f12cf86fa40486dfd
import importlib.util
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(pc, tmp_path):
    return pc.ProjectConfig(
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


def _target(pc):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(mfl, tmp_path, data):
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(models / "m.yml"),
        rel_path="models/m.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(
        ref=ref, data=data, positions=_positions(data), scalar_texts={}
    )


TEMPLATE = {
    "name": "audit",
    "columns": [
        {"name": "created_at", "type": "timestamp"},
        {"name": "updated_at", "type": "timestamp"},
    ],
}

FIRST = {
    "name": "first",
    "templates": ["audit"],
    "columns": [{"name": "id", "type": "bigint"}],
}

SECOND = {
    "name": "second",
    "templates": ["audit"],
    "columns": [{"name": "created_at", "type": "timestamp"}],
}


def _find_node(manifest, name):
    nodes = field(manifest, "nodes")
    if "entity.shop." + name in nodes:
        return nodes["entity.shop." + name]
    for node in nodes.values():
        if str(field(node, "name")).lower() == name:
            return node
    raise AssertionError("node " + name + " not in manifest")


def test_template_columns_appended_in_order_and_collision_is_e218(tmp_path):
    mfl = _load_dep("model-file-loader")
    pc = _load_dep("project-config")
    project = _project(pc, tmp_path)
    target = _target(pc)

    # First entity alone: compiles, template columns after own, in order.
    data_ok = {"version": 1, "templates": [TEMPLATE], "entities": [FIRST]}
    result = model_compiler.compile_documents(
        [_doc(mfl, tmp_path / "a", data_ok)], project, target
    )
    diags = field(result, "diagnostics")
    assert result.ok, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    node = _find_node(manifest, "first")
    names = [str(field(c, "name")) for c in field(node, "columns")]
    assert [n.lower() for n in names] == ["id", "created_at", "updated_at"]

    # Both entities: the second's template column collides with its own.
    data_both = {
        "version": 1,
        "templates": [TEMPLATE],
        "entities": [FIRST, SECOND],
    }
    result2 = model_compiler.compile_documents(
        [_doc(mfl, tmp_path / "b", data_both)], project, target
    )
    diags2 = field(result2, "diagnostics")
    e218 = [d for d in diags2 if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diags2]
    assert all(field(d, "severity") == "error" for d in e218)
    for d in e218:
        n = field(d, "node")
        if n is not None:
            assert n != "entity.shop.first"
    assert any(
        field(d, "node") in (None, "entity.shop.second") for d in e218
    )
    assert not result2.ok
    assert field(result2, "manifest") is None