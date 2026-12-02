# hotdocs-criterion: sha256:dc05cffa60082a886aeb8c8b3c0a000fd9d1460e5386e20a79ab5ffd8f937559
import importlib.util
import sys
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _escape(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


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


def _project(tmp_path):
    pc = _dep("project-config")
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
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target(tmp_path):
    pc = _dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(tmp_path / "dev.duckdb")},
    )


def _doc(tmp_path, data):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(models / "shop.yml"),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _template():
    return {
        "name": "audit",
        "columns": [
            {"name": "created_at", "type": "timestamp"},
            {"name": "updated_at", "type": "timestamp"},
        ],
    }


def _first_entity():
    return {
        "name": "orders",
        "schema": "main",
        "templates": ["audit"],
        "columns": [{"name": "id", "type": "bigint"}],
    }


def _second_entity():
    return {
        "name": "events",
        "schema": "main",
        "templates": ["audit"],
        "columns": [{"name": "created_at", "type": "timestamp"}],
    }


def test_template_columns_appended_in_order(tmp_path):
    data = {
        "version": 1,
        "templates": [_template()],
        "entities": [_first_entity()],
    }
    result = model_compiler.compile_documents(
        [_doc(tmp_path, data)], _project(tmp_path), _target(tmp_path)
    )
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "created_at", "updated_at"]


def test_template_column_clashing_with_own_column_is_e218(tmp_path):
    data = {
        "version": 1,
        "templates": [_template()],
        "entities": [_first_entity(), _second_entity()],
    }
    result = model_compiler.compile_documents(
        [_doc(tmp_path, data)], _project(tmp_path), _target(tmp_path)
    )
    diags = field(result, "diagnostics")
    e218 = [d for d in diags if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in e218)
    assert all(field(d, "node") != "entity.shop.orders" for d in e218)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None