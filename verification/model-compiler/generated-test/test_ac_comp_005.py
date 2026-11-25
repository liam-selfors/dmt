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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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


def _project_and_target(tmp_path):
    project_config = load_dep("project-config")
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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
    target = project_config.TargetConfig(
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
    loader = load_dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "shop.yml"
    file_path.write_text("version: 1\n")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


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
        "templates": ["audit"],
        "columns": [{"name": "id", "type": "bigint", "primary_key": True}],
    }


def _second_entity():
    return {
        "name": "events",
        "templates": ["audit"],
        "columns": [{"name": "created_at", "type": "timestamp"}],
    }


def test_template_columns_appended_in_order_and_conflict_is_e218(tmp_path):
    project, target = _project_and_target(tmp_path)

    # Both entities together: the second one conflicts with the template.
    data_both = {
        "version": 1,
        "templates": [_template()],
        "entities": [_first_entity(), _second_entity()],
    }
    result = model_compiler.compile_documents([_doc(tmp_path, data_both)], project, target)
    diagnostics = list(field(result, "diagnostics"))
    e218 = [d for d in diagnostics if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diagnostics]
    assert all(field(d, "severity") == "error" for d in e218)
    nodes = [field(d, "node") for d in e218 if field(d, "node") is not None]
    for n in nodes:
        assert n == "entity.shop.events"
    assert not any(n == "entity.shop.orders" for n in nodes)
    assert field(result, "manifest") is None

    # The first entity alone compiles, with template columns appended in order.
    data_first = {
        "version": 1,
        "templates": [_template()],
        "entities": [_first_entity()],
    }
    result2 = model_compiler.compile_documents([_doc(tmp_path, data_first)], project, target)
    diagnostics2 = list(field(result2, "diagnostics"))
    assert not any(field(d, "severity") == "error" for d in diagnostics2), [str(d) for d in diagnostics2]
    manifest = field(result2, "manifest")
    assert manifest is not None
    nodes2 = field(manifest, "nodes")
    node = nodes2["entity.shop.orders"]
    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "created_at", "updated_at"]